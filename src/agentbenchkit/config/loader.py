"""Standard-library JSON loader and schema validator for evaluation suites."""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, is_dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, cast

from agentbenchkit.contracts.models import SCHEMA_VERSION, Task

__all__ = [
    "SUPPORTED_ASSERTION_TYPES",
    "AssertionSpec",
    "SuiteConfig",
    "SuiteConfigError",
    "load_suite_json",
    "parse_suite_mapping",
]

SUPPORTED_ASSERTION_TYPES: Final[frozenset[str]] = frozenset(
    {
        "exact_match",
        "contains_text",
        "matches_regex",
        "json_matches",
        "tool_called",
        "tool_order",
        "forbid_tools",
        "require_state_before_tool",
        "max_tool_calls",
        "max_latency_ms",
        "max_total_tokens",
    }
)

_ALLOWED_ROOT_KEYS: Final[frozenset[str]] = frozenset(
    {"schema_version", "suite_name", "tasks", "assertions", "metadata"}
)
_ALLOWED_TASK_KEYS: Final[frozenset[str]] = frozenset(
    {"task_id", "prompt", "metadata", "tags", "timeout_seconds"}
)
_ALLOWED_ASSERTION_KEYS: Final[frozenset[str]] = frozenset({"type", "params", "name"})


class SuiteConfigError(ValueError):
    """Raised when an evaluation suite configuration is invalid."""

    def __init__(self, message: str, *, field_path: str | None = None) -> None:
        self.field_path: str | None = field_path
        formatted = f"{field_path}: {message}" if field_path else message
        super().__init__(formatted)


def _require_non_empty_str(value: object, field_path: str) -> str:
    if not isinstance(value, str):
        raise SuiteConfigError(
            f"must be a string, got {type(value).__name__}",
            field_path=field_path,
        )
    if not value.strip():
        raise SuiteConfigError("must be a non-empty string", field_path=field_path)
    return value


def _require_optional_non_empty_str(value: object, field_path: str) -> str | None:
    if value is None:
        return None
    return _require_non_empty_str(value, field_path)


def _require_str(value: object, field_path: str) -> str:
    if not isinstance(value, str):
        raise SuiteConfigError(
            f"must be a string, got {type(value).__name__}",
            field_path=field_path,
        )
    return value


def _require_optional_positive_float(value: object, field_path: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SuiteConfigError(
            f"must be a positive number, got {type(value).__name__}",
            field_path=field_path,
        )
    result = float(value)
    if not math.isfinite(result):
        raise SuiteConfigError(
            f"must be finite, got {value!r}",
            field_path=field_path,
        )
    if result <= 0.0:
        raise SuiteConfigError(
            f"must be positive, got {value}",
            field_path=field_path,
        )
    return result + 0.0


def _require_sequence(value: object, field_path: str, expected_label: str) -> Sequence[Any]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise SuiteConfigError(
            f"must be a sequence of {expected_label}, got {type(value).__name__}",
            field_path=field_path,
        )
    return value


def _require_str_mapping(value: object, field_path: str | None) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SuiteConfigError(
            f"must be a mapping, got {type(value).__name__}",
            field_path=field_path,
        )
    for key in value:
        if not isinstance(key, str):
            raise SuiteConfigError(
                f"keys must be strings, got {type(key).__name__}",
                field_path=field_path,
            )
    return cast(Mapping[str, Any], value)


def _reject_unknown_keys(
    mapping: Mapping[str, Any],
    allowed: frozenset[str],
    *,
    scope: str,
    prefix: str = "",
) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        joined = ", ".join(repr(key) for key in unknown)
        field_path = f"{prefix}.{unknown[0]}" if prefix else unknown[0]
        raise SuiteConfigError(
            f"unknown {scope} key(s): {joined}",
            field_path=field_path,
        )


def _freeze_value(value: Any, field_path: str, *, _seen: set[int] | None = None) -> Any:
    seen = set() if _seen is None else _seen
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in seen:
            raise SuiteConfigError(
                "cyclic container references are not supported",
                field_path=field_path,
            )
        seen.add(obj_id)
        try:
            frozen: dict[str, Any] = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise SuiteConfigError(
                        f"keys must be strings, got {type(key).__name__}",
                        field_path=field_path,
                    )
                frozen[key] = _freeze_value(item, f"{field_path}.{key}", _seen=seen)
            return MappingProxyType(frozen)
        finally:
            seen.discard(obj_id)
    if isinstance(value, list | tuple):
        obj_id = id(value)
        if obj_id in seen:
            raise SuiteConfigError(
                "cyclic container references are not supported",
                field_path=field_path,
            )
        seen.add(obj_id)
        try:
            return tuple(_freeze_value(item, field_path, _seen=seen) for item in value)
        finally:
            seen.discard(obj_id)
    if isinstance(value, set | frozenset):
        obj_id = id(value)
        if obj_id in seen:
            raise SuiteConfigError(
                "cyclic container references are not supported",
                field_path=field_path,
            )
        seen.add(obj_id)
        try:
            return frozenset(_freeze_value(item, field_path, _seen=seen) for item in value)
        finally:
            seen.discard(obj_id)
    if (
        is_dataclass(value)
        and not isinstance(value, type)
        and getattr(getattr(value, "__dataclass_params__", None), "frozen", False)
    ):
        return value
    return copy.deepcopy(value)


def _freeze_str_mapping(value: object, field_path: str) -> Mapping[str, Any]:
    mapping = _require_str_mapping(value, field_path)
    return cast(Mapping[str, Any], _freeze_value(mapping, field_path))


def _require_assertion_type(value: object, field_path: str) -> str:
    assertion_type = _require_non_empty_str(value, field_path)
    if assertion_type not in SUPPORTED_ASSERTION_TYPES:
        allowed = ", ".join(sorted(SUPPORTED_ASSERTION_TYPES))
        raise SuiteConfigError(
            f"unsupported assertion type {assertion_type!r}; supported types: {allowed}",
            field_path=field_path,
        )
    return assertion_type


def _require_schema_version(value: object) -> str:
    if not isinstance(value, str):
        raise SuiteConfigError(
            f"must be a string matching {SCHEMA_VERSION!r}, got {type(value).__name__}",
            field_path="schema_version",
        )
    if value != SCHEMA_VERSION:
        raise SuiteConfigError(
            f"unsupported schema_version {value!r}; expected {SCHEMA_VERSION!r}",
            field_path="schema_version",
        )
    return value


@dataclass(frozen=True, slots=True)
class AssertionSpec:
    """Immutable specification for a deterministic evaluation assertion."""

    type: str
    params: Mapping[str, Any]
    name: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", _require_assertion_type(self.type, "type"))
        object.__setattr__(self, "params", _freeze_str_mapping(self.params, "params"))
        object.__setattr__(self, "name", _require_optional_non_empty_str(self.name, "name"))


@dataclass(frozen=True, slots=True)
class SuiteConfig:
    """Immutable, validated configuration for an evaluation suite.

    ``tasks`` may be empty (``()``) to mirror :class:`agentbenchkit.contracts.EvalReport`,
    which permits an empty ``results`` tuple.
    """

    schema_version: str
    suite_name: str
    tasks: tuple[Task, ...]
    assertions: tuple[AssertionSpec, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "schema_version",
            _require_schema_version(self.schema_version),
        )
        object.__setattr__(
            self,
            "suite_name",
            _require_non_empty_str(self.suite_name, "suite_name"),
        )

        raw_tasks = _require_sequence(self.tasks, "tasks", "Task")
        seen_task_ids: dict[str, int] = {}
        tasks: list[Task] = []
        for index, task in enumerate(raw_tasks):
            if not isinstance(task, Task):
                raise SuiteConfigError(
                    f"must be a Task, got {type(task).__name__}",
                    field_path=f"tasks[{index}]",
                )
            if task.task_id in seen_task_ids:
                first_index = seen_task_ids[task.task_id]
                raise SuiteConfigError(
                    f"duplicate task_id {task.task_id!r} (first defined at tasks[{first_index}])",
                    field_path=f"tasks[{index}].task_id",
                )
            seen_task_ids[task.task_id] = index
            tasks.append(task)
        object.__setattr__(self, "tasks", tuple(tasks))

        raw_assertions = _require_sequence(self.assertions, "assertions", "AssertionSpec")
        assertions: list[AssertionSpec] = []
        for index, assertion in enumerate(raw_assertions):
            if not isinstance(assertion, AssertionSpec):
                raise SuiteConfigError(
                    f"must be an AssertionSpec, got {type(assertion).__name__}",
                    field_path=f"assertions[{index}]",
                )
            assertions.append(assertion)
        object.__setattr__(self, "assertions", tuple(assertions))

        object.__setattr__(self, "metadata", _freeze_str_mapping(self.metadata, "metadata"))


def _parse_task(raw: object, index: int) -> Task:
    prefix = f"tasks[{index}]"
    mapping = _require_str_mapping(raw, prefix)
    _reject_unknown_keys(mapping, _ALLOWED_TASK_KEYS, scope="task", prefix=prefix)

    if "task_id" not in mapping:
        raise SuiteConfigError("is required", field_path=f"{prefix}.task_id")
    task_id = _require_non_empty_str(mapping["task_id"], f"{prefix}.task_id")

    if "prompt" not in mapping:
        raise SuiteConfigError("is required", field_path=f"{prefix}.prompt")
    prompt = _require_str(mapping["prompt"], f"{prefix}.prompt")

    metadata: Mapping[str, Any] = {}
    if "metadata" in mapping:
        metadata = _freeze_str_mapping(mapping["metadata"], f"{prefix}.metadata")

    tags: tuple[str, ...] = ()
    if "tags" in mapping:
        raw_tags = _require_sequence(mapping["tags"], f"{prefix}.tags", "strings")
        tags = tuple(
            _require_non_empty_str(tag, f"{prefix}.tags[{tag_index}]")
            for tag_index, tag in enumerate(raw_tags)
        )

    timeout_seconds: float | None = None
    if "timeout_seconds" in mapping:
        timeout_seconds = _require_optional_positive_float(
            mapping["timeout_seconds"],
            f"{prefix}.timeout_seconds",
        )

    try:
        return Task(
            task_id=task_id,
            prompt=prompt,
            metadata=metadata,
            tags=tags,
            timeout_seconds=timeout_seconds,
        )
    except (TypeError, ValueError) as exc:
        raise SuiteConfigError(str(exc), field_path=prefix) from exc


def _parse_assertion(raw: object, index: int) -> AssertionSpec:
    prefix = f"assertions[{index}]"
    mapping = _require_str_mapping(raw, prefix)
    _reject_unknown_keys(mapping, _ALLOWED_ASSERTION_KEYS, scope="assertion", prefix=prefix)

    if "type" not in mapping:
        raise SuiteConfigError("is required", field_path=f"{prefix}.type")
    assertion_type = _require_assertion_type(mapping["type"], f"{prefix}.type")

    if "params" not in mapping:
        raise SuiteConfigError("is required", field_path=f"{prefix}.params")
    params = _freeze_str_mapping(mapping["params"], f"{prefix}.params")

    name: str | None = None
    if "name" in mapping:
        name = _require_optional_non_empty_str(mapping["name"], f"{prefix}.name")

    return AssertionSpec(type=assertion_type, params=params, name=name)


def parse_suite_mapping(data: object) -> SuiteConfig:
    """Validate and parse an in-memory suite mapping into a :class:`SuiteConfig`.

    An empty ``tasks`` list (``[]``) is intentionally allowed to align with
    :class:`agentbenchkit.contracts.EvalReport`, which permits empty ``results``.
    Unknown top-level keys are rejected so configuration typos fail fast; store
    arbitrary custom attributes under ``metadata``.
    """
    root = _require_str_mapping(data, field_path=None)
    _reject_unknown_keys(root, _ALLOWED_ROOT_KEYS, scope="top-level")

    if "schema_version" not in root:
        raise SuiteConfigError("is required", field_path="schema_version")
    schema_version = _require_schema_version(root["schema_version"])

    if "suite_name" not in root:
        raise SuiteConfigError("is required", field_path="suite_name")
    suite_name = _require_non_empty_str(root["suite_name"], "suite_name")

    if "tasks" not in root:
        raise SuiteConfigError("is required", field_path="tasks")
    raw_tasks = _require_sequence(root["tasks"], "tasks", "task mappings")
    seen_task_ids: dict[str, int] = {}
    tasks: list[Task] = []
    for index, raw_task in enumerate(raw_tasks):
        task = _parse_task(raw_task, index)
        if task.task_id in seen_task_ids:
            first_index = seen_task_ids[task.task_id]
            raise SuiteConfigError(
                f"duplicate task_id {task.task_id!r} (first defined at tasks[{first_index}])",
                field_path=f"tasks[{index}].task_id",
            )
        seen_task_ids[task.task_id] = index
        tasks.append(task)

    assertions: tuple[AssertionSpec, ...] = ()
    if "assertions" in root:
        raw_assertions = _require_sequence(root["assertions"], "assertions", "assertion mappings")
        assertions = tuple(
            _parse_assertion(raw_assertion, index)
            for index, raw_assertion in enumerate(raw_assertions)
        )

    metadata: Mapping[str, Any] = {}
    if "metadata" in root:
        metadata = _freeze_str_mapping(root["metadata"], "metadata")

    return SuiteConfig(
        schema_version=schema_version,
        suite_name=suite_name,
        tasks=tuple(tasks),
        assertions=assertions,
        metadata=metadata,
    )


def load_suite_json(path: Path | str) -> SuiteConfig:
    """Load and validate an evaluation suite configuration from a UTF-8 JSON file."""
    file_path = Path(path)
    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise SuiteConfigError(
            f"failed to decode UTF-8 in {file_path}: {exc.reason}",
        ) from exc

    try:
        payload: Any = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise SuiteConfigError(
            f"invalid JSON in {file_path}: {exc.msg} (line {exc.lineno}, column {exc.colno})",
        ) from exc

    if not isinstance(payload, Mapping):
        raise SuiteConfigError(
            f"suite config root in {file_path} must be a JSON object, got {type(payload).__name__}",
        )

    return parse_suite_mapping(payload)
