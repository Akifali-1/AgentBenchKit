"""JSON deserialization helpers for AgentBenchKit evaluation reports."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn, cast

from agentbenchkit.contracts.models import (
    SCHEMA_VERSION,
    AssertionResult,
    EvalReport,
    EvalResult,
    RunStatus,
)

__all__ = [
    "load_report_json",
    "report_from_dict",
]

_VALID_STATUSES = frozenset({"completed", "failed", "timeout", "error"})


def _reject_json_constant(value: str) -> NoReturn:
    raise ValueError(f"non-standard JSON constant {value!r} is not allowed")


def _require_str_mapping(value: object, field_path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field_path} must be a JSON object, got {type(value).__name__}")
    for key in value:
        if not isinstance(key, str):
            raise ValueError(f"{field_path} keys must be strings, got {type(key).__name__}")
    return cast(Mapping[str, Any], value)


def _require_sequence(value: object, field_path: str) -> Sequence[Any]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise ValueError(f"{field_path} must be a JSON array, got {type(value).__name__}")
    return value


def _require_non_empty_str(value: object, field_path: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_path} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{field_path} must be a non-empty string")
    return value


def _require_str(value: object, field_path: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_path} must be a string, got {type(value).__name__}")
    return value


def _require_optional_str(value: object, field_path: str) -> str | None:
    if value is None:
        return None
    return _require_str(value, field_path)


def _require_bool(value: object, field_path: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field_path} must be a boolean, got {type(value).__name__}")
    return value


def _require_optional_non_negative_int(value: object, field_path: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_path} must be an integer, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{field_path} must be non-negative, got {value}")
    return value


def _require_optional_non_negative_float(value: object, field_path: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field_path} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_path} must be finite, got {value!r}")
    if result < 0.0:
        raise ValueError(f"{field_path} must be non-negative, got {value}")
    return result + 0.0


def _require_optional_unit_score(value: object, field_path: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field_path} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_path} must be finite, got {value!r}")
    if result < 0.0 or result > 1.0:
        raise ValueError(f"{field_path} must be between 0.0 and 1.0, got {value}")
    return result + 0.0


def _parse_assertion(raw: object, field_path: str) -> AssertionResult:
    mapping = _require_str_mapping(raw, field_path)
    if "name" not in mapping:
        raise ValueError(f"{field_path}.name is required")
    if "passed" not in mapping:
        raise ValueError(f"{field_path}.passed is required")

    name = _require_non_empty_str(mapping["name"], f"{field_path}.name")
    passed = _require_bool(mapping["passed"], f"{field_path}.passed")
    message = (
        _require_str(mapping["message"], f"{field_path}.message") if "message" in mapping else ""
    )
    score = (
        _require_optional_unit_score(mapping["score"], f"{field_path}.score")
        if "score" in mapping
        else None
    )
    evidence: Mapping[str, Any] = {}
    if "evidence" in mapping:
        evidence = _require_str_mapping(mapping["evidence"], f"{field_path}.evidence")

    try:
        return AssertionResult(
            name=name,
            passed=passed,
            message=message,
            score=score,
            evidence=evidence,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_path}: {exc}") from exc


def _parse_result(raw: object, field_path: str) -> EvalResult:
    mapping = _require_str_mapping(raw, field_path)
    if "task_id" not in mapping:
        raise ValueError(f"{field_path}.task_id is required")
    if "status" not in mapping:
        raise ValueError(f"{field_path}.status is required")

    task_id = _require_non_empty_str(mapping["task_id"], f"{field_path}.task_id")
    raw_status = mapping["status"]
    if not isinstance(raw_status, str) or raw_status not in _VALID_STATUSES:
        allowed = ", ".join(sorted(_VALID_STATUSES))
        raise ValueError(f"{field_path}.status must be one of {{{allowed}}}, got {raw_status!r}")
    status = cast(RunStatus, raw_status)

    assertions: tuple[AssertionResult, ...] = ()
    if "assertions" in mapping:
        raw_assertions = _require_sequence(mapping["assertions"], f"{field_path}.assertions")
        assertions = tuple(
            _parse_assertion(item, f"{field_path}.assertions[{idx}]")
            for idx, item in enumerate(raw_assertions)
        )

    duration_ms = (
        _require_optional_non_negative_float(mapping["duration_ms"], f"{field_path}.duration_ms")
        if "duration_ms" in mapping
        else None
    )
    error = (
        _require_optional_str(mapping["error"], f"{field_path}.error")
        if "error" in mapping
        else None
    )
    output = _require_str(mapping["output"], f"{field_path}.output") if "output" in mapping else ""
    prompt_tokens = (
        _require_optional_non_negative_int(mapping["prompt_tokens"], f"{field_path}.prompt_tokens")
        if "prompt_tokens" in mapping
        else None
    )
    completion_tokens = (
        _require_optional_non_negative_int(
            mapping["completion_tokens"], f"{field_path}.completion_tokens"
        )
        if "completion_tokens" in mapping
        else None
    )

    try:
        return EvalResult(
            task_id=task_id,
            status=status,
            assertions=assertions,
            duration_ms=duration_ms,
            error=error,
            output=output,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_path}: {exc}") from exc


def report_from_dict(data: object) -> EvalReport:
    """Reconstruct an :class:`EvalReport` from its canonical dictionary form.

    Validates required fields (``schema_version``, ``created_at``, ``results``)
    and field types, raising :class:`ValueError` on malformed input.
    """
    root = _require_str_mapping(data, "report")

    if "schema_version" not in root:
        raise ValueError("report.schema_version is required")
    schema_version = _require_non_empty_str(root["schema_version"], "report.schema_version")
    if schema_version != SCHEMA_VERSION:
        raise ValueError(
            f"report.schema_version unsupported value {schema_version!r}; "
            f"expected {SCHEMA_VERSION!r}"
        )

    if "created_at" not in root:
        raise ValueError("report.created_at is required")
    created_at = _require_non_empty_str(root["created_at"], "report.created_at")

    if "results" not in root:
        raise ValueError("report.results is required")
    raw_results = _require_sequence(root["results"], "report.results")
    results = tuple(
        _parse_result(item, f"report.results[{idx}]") for idx, item in enumerate(raw_results)
    )

    suite_name = (
        _require_str(root["suite_name"], "report.suite_name") if "suite_name" in root else ""
    )

    if "summary" in root:
        _require_str_mapping(root["summary"], "report.summary")

    metadata: Mapping[str, Any] = {}
    if "metadata" in root:
        metadata = _require_str_mapping(root["metadata"], "report.metadata")

    try:
        return EvalReport(
            created_at=created_at,
            schema_version=schema_version,
            suite_name=suite_name,
            results=results,
            metadata=metadata,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"report: {exc}") from exc


def load_report_json(path: Path | str) -> EvalReport:
    """Load and validate an :class:`EvalReport` from a UTF-8 JSON file.

    Raises :class:`ValueError` if the file cannot be read, contains invalid
    UTF-8 or JSON, or does not conform to the canonical report schema.
    """
    file_path = Path(path)
    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"failed to read report {file_path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"failed to decode UTF-8 in {file_path}: {exc.reason}") from exc

    try:
        payload: Any = json.loads(raw_text, parse_constant=_reject_json_constant)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"invalid JSON in {file_path}: {exc.msg} (line {exc.lineno}, column {exc.colno})"
        ) from exc
    except RecursionError as exc:
        raise ValueError(f"invalid JSON in {file_path}: nesting depth limit exceeded") from exc
    except ValueError as exc:
        raise ValueError(f"invalid JSON in {file_path}: {exc}") from exc

    return report_from_dict(payload)
