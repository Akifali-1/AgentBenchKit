"""Content-addressed, JSON-only offline evaluation cache."""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import stat
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from agentbenchkit.contracts.models import AssertionResult, EvalResult, Task
from agentbenchkit.reporting.redaction import redact_secrets

__all__ = [
    "CACHE_SCHEMA_VERSION",
    "JsonEvalCache",
    "build_cache_key",
]

CACHE_SCHEMA_VERSION: Final[str] = "1.0"

_CACHE_KEY_RE: Final[re.Pattern[str]] = re.compile(r"\A[0-9a-f]{64}\Z")
_JSON_SUFFIX: Final[str] = ".json"


def _validate_cache_key(key: object) -> str:
    """Validate that ``key`` is a lowercase 64-character SHA-256 hex digest."""
    if not isinstance(key, str):
        raise TypeError(f"cache key must be a string, got {type(key).__name__}")
    if not _CACHE_KEY_RE.fullmatch(key):
        raise ValueError("cache key must be a 64-character lowercase hexadecimal SHA-256 digest")
    return key


def _require_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_finite_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    return result


def _require_optional_positive_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    result = _require_finite_float(value, field_name)
    if result <= 0.0:
        raise ValueError(f"{field_name} must be positive, got {value!r}")
    return result


def _normalize_extra_keys(extra_keys: Iterable[str]) -> tuple[str, ...]:
    if isinstance(extra_keys, str | bytes):
        raise TypeError("extra_redact_keys must be an iterable of key names, not str or bytes")
    keys = tuple(extra_keys)
    for index, key in enumerate(keys):
        if not isinstance(key, str):
            raise TypeError(
                f"extra_redact_keys[{index}] must be a string, got {type(key).__name__}"
            )
    return keys


def _normalize_json_value(value: Any, *, _seen: set[int] | None = None) -> Any:
    """Convert mappings and sequences to plain JSON-ready containers, rejecting cycles."""
    seen = set() if _seen is None else _seen
    if isinstance(value, float):
        return value + 0.0
    if isinstance(value, str | int | bool) or value is None:
        return value
    if isinstance(value, bytes | bytearray):
        raise TypeError(f"value of type {type(value).__name__} is not JSON serializable")
    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            normalized: dict[str, Any] = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError(f"mapping keys must be strings, got {type(key).__name__}")
                normalized[key] = _normalize_json_value(item, _seen=seen)
            return normalized
        finally:
            seen.discard(obj_id)
    if isinstance(value, Sequence):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            return [_normalize_json_value(item, _seen=seen) for item in value]
        finally:
            seen.discard(obj_id)
    raise TypeError(f"value of type {type(value).__name__} is not JSON serializable")


def _normalize_evaluator_config(
    evaluator_config: Mapping[str, Any] | Sequence[Any] | str,
) -> Any:
    if isinstance(evaluator_config, str):
        return evaluator_config
    if isinstance(evaluator_config, bytes | bytearray):
        raise TypeError(
            f"evaluator_config must be a mapping, sequence, or str, "
            f"got {type(evaluator_config).__name__}"
        )
    if isinstance(evaluator_config, Mapping | Sequence):
        return _normalize_json_value(evaluator_config)
    raise TypeError(
        f"evaluator_config must be a mapping, sequence, or str, "
        f"got {type(evaluator_config).__name__}"
    )


def build_cache_key(
    task: Task,
    *,
    adapter_version: str,
    evaluator_config: Mapping[str, Any] | Sequence[Any] | str = (),
) -> str:
    """Build a deterministic SHA-256 cache key for a task evaluation input."""
    if not isinstance(task, Task):
        raise TypeError(f"task must be a Task, got {type(task).__name__}")
    validated_adapter_version = _require_non_empty_str(adapter_version, "adapter_version")
    payload = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "task": _normalize_json_value(task.to_dict()),
        "adapter_version": validated_adapter_version,
        "evaluator_config": _normalize_evaluator_config(evaluator_config),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _deserialize_assertion(raw: object) -> AssertionResult | None:
    if not isinstance(raw, dict):
        return None
    if "name" not in raw or "passed" not in raw:
        return None
    evidence = raw.get("evidence", {})
    if not isinstance(evidence, dict):
        return None
    try:
        return AssertionResult(
            name=raw["name"],
            passed=raw["passed"],
            message=raw.get("message", ""),
            score=raw.get("score"),
            evidence=evidence,
        )
    except (TypeError, ValueError):
        return None


def _deserialize_eval_result(raw: object) -> EvalResult | None:
    if not isinstance(raw, dict):
        return None
    if "task_id" not in raw or "status" not in raw:
        return None
    raw_assertions = raw.get("assertions", [])
    if not isinstance(raw_assertions, list):
        return None
    assertions: list[AssertionResult] = []
    for item in raw_assertions:
        assertion = _deserialize_assertion(item)
        if assertion is None:
            return None
        assertions.append(assertion)
    try:
        return EvalResult(
            task_id=raw["task_id"],
            status=raw["status"],
            assertions=tuple(assertions),
            duration_ms=raw.get("duration_ms"),
            error=raw.get("error"),
            output=raw.get("output", ""),
            prompt_tokens=raw.get("prompt_tokens"),
            completion_tokens=raw.get("completion_tokens"),
        )
    except (TypeError, ValueError):
        return None


class JsonEvalCache:
    """Offline content-addressed JSON cache for :class:`EvalResult` entries.

    Entries are stored as UTF-8 JSON files named ``<sha256>.json`` directly
    inside ``cache_dir``. Pickle and other unsafe deserialization formats are
    never used. Secret redaction is enabled by default before writing to disk.
    """

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        ttl_seconds: float | None = None,
        redact: bool = True,
        extra_redact_keys: Iterable[str] = (),
        clock: Callable[[], float] | None = None,
    ) -> None:
        if isinstance(cache_dir, str):
            if not cache_dir.strip():
                raise ValueError("cache_dir must be a non-empty path")
            self._cache_dir = Path(cache_dir)
        elif isinstance(cache_dir, Path):
            self._cache_dir = cache_dir
        else:
            raise TypeError(f"cache_dir must be a Path or str, got {type(cache_dir).__name__}")
        self._ttl_seconds = _require_optional_positive_float(ttl_seconds, "ttl_seconds")
        if not isinstance(redact, bool):
            raise TypeError(f"redact must be a bool, got {type(redact).__name__}")
        self._redact = redact
        self._extra_redact_keys = _normalize_extra_keys(extra_redact_keys)
        if clock is None:
            self._clock: Callable[[], float] = time.time
        elif callable(clock):
            self._clock = clock
        else:
            raise TypeError(f"clock must be callable or None, got {type(clock).__name__}")

    @property
    def cache_dir(self) -> Path:
        """Return the directory containing cached JSON entries."""
        return self._cache_dir

    @property
    def ttl_seconds(self) -> float | None:
        """Return the entry TTL in seconds, or ``None`` when entries do not expire."""
        return self._ttl_seconds

    @property
    def redact(self) -> bool:
        """Return whether secret redaction is applied when persisting entries."""
        return self._redact

    def _entry_path(self, key: str) -> Path:
        validated = _validate_cache_key(key)
        return self._cache_dir / f"{validated}{_JSON_SUFFIX}"

    def get(self, key: str) -> EvalResult | None:
        """Return the cached :class:`EvalResult` for ``key``, or ``None`` on miss.

        Missing, expired, future-dated (when TTL is enabled), schema-mismatched,
        or corrupted cache files are treated safely as cache misses without
        raising. Invalid keys still raise :class:`TypeError` or
        :class:`ValueError`.
        """
        path = self._entry_path(key)
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        try:
            if not hasattr(os, "O_NOFOLLOW") and path.is_symlink():
                return None
            fd = os.open(path, flags)
        except OSError:
            return None

        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            with os.fdopen(fd, "rb") as handle:
                fd = -1
                raw_text = handle.read().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        finally:
            if fd >= 0:
                with contextlib.suppress(OSError):
                    os.close(fd)

        try:
            envelope = json.loads(raw_text)
        except (RecursionError, ValueError, TypeError):
            return None

        if not isinstance(envelope, dict):
            return None

        schema_version = envelope.get("schema_version")
        if not isinstance(schema_version, str) or schema_version != CACHE_SCHEMA_VERSION:
            return None

        stored_at = envelope.get("stored_at")
        if isinstance(stored_at, bool) or not isinstance(stored_at, int | float):
            return None
        try:
            if not math.isfinite(stored_at):
                return None
        except OverflowError:
            return None

        if self._ttl_seconds is not None:
            now = _require_finite_float(self._clock(), "clock()")
            if stored_at > now or now - stored_at > self._ttl_seconds:
                return None

        return _deserialize_eval_result(envelope.get("result"))

    def set(self, key: str, result: EvalResult) -> Path:
        """Persist ``result`` atomically under ``key`` and return the written path."""
        target = self._entry_path(key)
        if not isinstance(result, EvalResult):
            raise TypeError(f"result must be an EvalResult, got {type(result).__name__}")

        result_payload = result.to_dict()
        if self._redact:
            result_payload = redact_secrets(
                result_payload,
                extra_keys=self._extra_redact_keys,
            )

        stored_at = _require_finite_float(self._clock(), "clock()")
        envelope = {
            "schema_version": CACHE_SCHEMA_VERSION,
            "stored_at": stored_at,
            "result": result_payload,
        }
        serialized = json.dumps(
            envelope,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

        self._cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._cache_dir,
                prefix=f".{target.stem}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            tmp_path.replace(target)
            return target
        except BaseException:
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    tmp_path.unlink(missing_ok=True)
            raise

    def delete(self, key: str) -> bool:
        """Delete the cache entry for ``key`` if present and return whether it existed."""
        target = self._entry_path(key)
        try:
            target.unlink()
        except FileNotFoundError:
            return False
        return True

    def clear(self) -> int:
        """Remove valid ``<64-hex>.json`` entries from ``cache_dir`` and return the count.

        Unrelated files, subdirectories, and symlinks are left untouched.
        """
        if not self._cache_dir.exists() or not self._cache_dir.is_dir():
            return 0
        removed = 0
        for entry in self._cache_dir.iterdir():
            if not entry.name.endswith(_JSON_SUFFIX):
                continue
            stem = entry.name[: -len(_JSON_SUFFIX)]
            if not _CACHE_KEY_RE.fullmatch(stem):
                continue
            if entry.is_symlink() or not entry.is_file():
                continue
            try:
                entry.unlink()
            except FileNotFoundError:
                continue
            removed += 1
        return removed
