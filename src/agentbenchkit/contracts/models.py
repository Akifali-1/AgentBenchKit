"""Immutable, validated data contracts for AgentBenchKit evaluations."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, is_dataclass
from types import MappingProxyType
from typing import Any, Final, Literal, TypeVar, cast

__all__ = [
    "SCHEMA_VERSION",
    "AgentRun",
    "AssertionResult",
    "EvalReport",
    "EvalResult",
    "RunStatus",
    "Task",
    "ToolCall",
    "TrajectoryEvent",
]

SCHEMA_VERSION: Final[str] = "1.0"

RunStatus = Literal["completed", "failed", "timeout", "error"]
_VALID_RUN_STATUSES: Final[frozenset[str]] = frozenset({"completed", "failed", "timeout", "error"})

_T = TypeVar("_T")


def _require_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_optional_non_empty_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_non_empty_str(value, field_name)


def _require_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string, got {type(value).__name__}")
    return value


def _require_optional_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_str(value, field_name)


def _require_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be a bool, got {type(value).__name__}")
    return value


def _require_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return value


def _require_optional_non_negative_int(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    return _require_non_negative_int(value, field_name)


def _require_finite_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    # Normalize IEEE-754 -0.0 to +0.0 without floating-point equality comparison.
    return result + 0.0


def _require_optional_non_negative_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    result = _require_finite_float(value, field_name)
    if result < 0.0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return result


def _require_optional_positive_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    result = _require_finite_float(value, field_name)
    if result <= 0.0:
        raise ValueError(f"{field_name} must be positive, got {value}")
    return result


def _require_optional_unit_score(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    result = _require_finite_float(value, field_name)
    if result < 0.0 or result > 1.0:
        raise ValueError(f"{field_name} must be between 0.0 and 1.0, got {value}")
    return result


def _require_run_status(value: object) -> RunStatus:
    if not isinstance(value, str) or value not in _VALID_RUN_STATUSES:
        allowed = ", ".join(sorted(_VALID_RUN_STATUSES))
        raise ValueError(f"status must be one of {{{allowed}}}, got {value!r}")
    return cast(RunStatus, value)


def _freeze_value(
    value: Any,
    context: str,
    *,
    require_str_keys: bool = True,
    _seen: set[int] | None = None,
) -> Any:
    seen = set() if _seen is None else _seen
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            frozen: dict[Any, Any] = {}
            for key, item in value.items():
                if require_str_keys and not isinstance(key, str):
                    raise TypeError(f"{context} keys must be strings, got {type(key).__name__}")
                frozen_key = (
                    key
                    if isinstance(key, str)
                    else _freeze_value(key, context, require_str_keys=require_str_keys, _seen=seen)
                )
                frozen[frozen_key] = _freeze_value(
                    item,
                    f"{context}.{key}",
                    require_str_keys=require_str_keys,
                    _seen=seen,
                )
            return MappingProxyType(frozen)
        finally:
            seen.discard(obj_id)
    if isinstance(value, list | tuple):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            return tuple(
                _freeze_value(item, context, require_str_keys=require_str_keys, _seen=seen)
                for item in value
            )
        finally:
            seen.discard(obj_id)
    if isinstance(value, set | frozenset):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            return frozenset(
                _freeze_value(item, context, require_str_keys=require_str_keys, _seen=seen)
                for item in value
            )
        finally:
            seen.discard(obj_id)
    if is_dataclass(value) and not isinstance(value, type):
        if isinstance(value, _CONTRACT_TYPES):
            return value
        if getattr(getattr(value, "__dataclass_params__", None), "frozen", False):
            return value
    return copy.deepcopy(value)


def _freeze_str_mapping(value: object, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{field_name} must be a mapping, got {type(value).__name__}")
    return cast(Mapping[str, Any], _freeze_value(value, field_name, require_str_keys=True))


def _thaw_value(value: Any, *, _seen: set[int] | None = None) -> Any:
    seen = set() if _seen is None else _seen
    if isinstance(value, _CONTRACT_TYPES):
        return value.to_dict()
    if isinstance(value, Mapping):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            sorted_keys = (
                sorted(value)
                if all(isinstance(key, str) for key in value)
                else sorted(value, key=lambda key: (type(key).__name__, repr(key)))
            )
            return {key: _thaw_value(value[key], _seen=seen) for key in sorted_keys}
        finally:
            seen.discard(obj_id)
    if isinstance(value, tuple | list):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            return [_thaw_value(item, _seen=seen) for item in value]
        finally:
            seen.discard(obj_id)
    if isinstance(value, frozenset | set):
        obj_id = id(value)
        if obj_id in seen:
            raise ValueError("cyclic container references are not supported")
        seen.add(obj_id)
        try:
            thawed = [_thaw_value(item, _seen=seen) for item in value]
            return sorted(thawed, key=lambda item: (type(item).__name__, repr(item)))
        finally:
            seen.discard(obj_id)
    return value


def _thaw_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    return {key: _thaw_value(value[key]) for key in sorted(value)}


def _coerce_tags(value: object) -> tuple[str, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise TypeError(f"tags must be a sequence of strings, got {type(value).__name__}")
    return tuple(_require_non_empty_str(item, f"tags[{index}]") for index, item in enumerate(value))


def _coerce_items(value: object, item_type: type[_T], field_name: str) -> tuple[_T, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise TypeError(
            f"{field_name} must be a sequence of {item_type.__name__}, got {type(value).__name__}"
        )
    items: list[_T] = []
    for index, item in enumerate(value):
        if not isinstance(item, item_type):
            raise TypeError(
                f"{field_name}[{index}] must be {item_type.__name__}, got {type(item).__name__}"
            )
        items.append(item)
    return tuple(items)


@dataclass(frozen=True, slots=True)
class ToolCall:
    """Immutable record of a single tool invocation performed by an agent."""

    name: str
    arguments: Mapping[str, Any]
    result: Any = None
    error: str | None = None
    duration_ms: float | None = None
    call_index: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _require_non_empty_str(self.name, "name"))
        object.__setattr__(
            self,
            "arguments",
            _freeze_str_mapping(self.arguments, "arguments"),
        )
        object.__setattr__(
            self,
            "result",
            _freeze_value(self.result, "result", require_str_keys=False),
        )
        object.__setattr__(self, "error", _require_optional_str(self.error, "error"))
        object.__setattr__(
            self,
            "duration_ms",
            _require_optional_non_negative_float(self.duration_ms, "duration_ms"),
        )
        object.__setattr__(
            self,
            "call_index",
            _require_optional_non_negative_int(self.call_index, "call_index"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic dict representation.

        The output is JSON-serializable when ``arguments``, ``result``, and their
        nested keys/values contain only JSON-compatible types (note that
        ``bytes`` values and non-string keys in ``result`` are preserved).
        """
        return {
            "name": self.name,
            "arguments": _thaw_mapping(self.arguments),
            "result": _thaw_value(self.result),
            "error": self.error,
            "duration_ms": self.duration_ms,
            "call_index": self.call_index,
        }


@dataclass(frozen=True, slots=True)
class TrajectoryEvent:
    """Immutable event emitted along an agent execution trajectory."""

    event_type: str
    sequence_index: int
    timestamp: str | None = None
    agent_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    tool_call: ToolCall | None = None
    model_name: str | None = None
    attributes: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "event_type",
            _require_non_empty_str(self.event_type, "event_type"),
        )
        object.__setattr__(
            self,
            "sequence_index",
            _require_non_negative_int(self.sequence_index, "sequence_index"),
        )
        object.__setattr__(
            self,
            "timestamp",
            _require_optional_non_empty_str(self.timestamp, "timestamp"),
        )
        object.__setattr__(
            self,
            "agent_id",
            _require_optional_non_empty_str(self.agent_id, "agent_id"),
        )
        object.__setattr__(
            self,
            "span_id",
            _require_optional_non_empty_str(self.span_id, "span_id"),
        )
        object.__setattr__(
            self,
            "parent_span_id",
            _require_optional_non_empty_str(self.parent_span_id, "parent_span_id"),
        )
        if self.tool_call is not None and not isinstance(self.tool_call, ToolCall):
            raise TypeError(
                f"tool_call must be a ToolCall or None, got {type(self.tool_call).__name__}"
            )
        object.__setattr__(
            self,
            "model_name",
            _require_optional_non_empty_str(self.model_name, "model_name"),
        )
        object.__setattr__(
            self,
            "attributes",
            _freeze_str_mapping(self.attributes, "attributes"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "event_type": self.event_type,
            "sequence_index": self.sequence_index,
            "timestamp": self.timestamp,
            "agent_id": self.agent_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "tool_call": self.tool_call.to_dict() if self.tool_call is not None else None,
            "model_name": self.model_name,
            "attributes": _thaw_mapping(self.attributes),
        }


@dataclass(frozen=True, slots=True)
class Task:
    """Immutable definition of an evaluation task."""

    task_id: str
    prompt: str
    metadata: Mapping[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    timeout_seconds: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "task_id", _require_non_empty_str(self.task_id, "task_id"))
        object.__setattr__(self, "prompt", _require_str(self.prompt, "prompt"))
        object.__setattr__(self, "metadata", _freeze_str_mapping(self.metadata, "metadata"))
        object.__setattr__(self, "tags", _coerce_tags(self.tags))
        object.__setattr__(
            self,
            "timeout_seconds",
            _require_optional_positive_float(self.timeout_seconds, "timeout_seconds"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "task_id": self.task_id,
            "prompt": self.prompt,
            "metadata": _thaw_mapping(self.metadata),
            "tags": list(self.tags),
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True, slots=True)
class AgentRun:
    """Immutable record of executing an agent against a task."""

    task_id: str
    output: str = ""
    status: RunStatus = "completed"
    tool_calls: tuple[ToolCall, ...] = ()
    trajectory: tuple[TrajectoryEvent, ...] = ()
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: float | None = None
    error: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "task_id", _require_non_empty_str(self.task_id, "task_id"))
        object.__setattr__(self, "output", _require_str(self.output, "output"))
        object.__setattr__(self, "status", _require_run_status(self.status))
        object.__setattr__(
            self,
            "tool_calls",
            _coerce_items(self.tool_calls, ToolCall, "tool_calls"),
        )
        object.__setattr__(
            self,
            "trajectory",
            _coerce_items(self.trajectory, TrajectoryEvent, "trajectory"),
        )
        object.__setattr__(
            self,
            "prompt_tokens",
            _require_optional_non_negative_int(self.prompt_tokens, "prompt_tokens"),
        )
        object.__setattr__(
            self,
            "completion_tokens",
            _require_optional_non_negative_int(self.completion_tokens, "completion_tokens"),
        )
        object.__setattr__(
            self,
            "latency_ms",
            _require_optional_non_negative_float(self.latency_ms, "latency_ms"),
        )
        object.__setattr__(self, "error", _require_optional_str(self.error, "error"))
        object.__setattr__(self, "metadata", _freeze_str_mapping(self.metadata, "metadata"))

    @property
    def total_tokens(self) -> int | None:
        """Return ``prompt_tokens + completion_tokens`` when both are known, else ``None``."""
        if self.prompt_tokens is None or self.completion_tokens is None:
            return None
        return self.prompt_tokens + self.completion_tokens

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "task_id": self.task_id,
            "output": self.output,
            "status": self.status,
            "tool_calls": [tool_call.to_dict() for tool_call in self.tool_calls],
            "trajectory": [event.to_dict() for event in self.trajectory],
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "metadata": _thaw_mapping(self.metadata),
        }


@dataclass(frozen=True, slots=True)
class AssertionResult:
    """Immutable outcome of evaluating a single deterministic assertion."""

    name: str
    passed: bool
    message: str = ""
    score: float | None = None
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _require_non_empty_str(self.name, "name"))
        object.__setattr__(self, "passed", _require_bool(self.passed, "passed"))
        object.__setattr__(self, "message", _require_str(self.message, "message"))
        object.__setattr__(self, "score", _require_optional_unit_score(self.score, "score"))
        object.__setattr__(self, "evidence", _freeze_str_mapping(self.evidence, "evidence"))

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "name": self.name,
            "passed": self.passed,
            "message": self.message,
            "score": self.score,
            "evidence": _thaw_mapping(self.evidence),
        }


@dataclass(frozen=True, slots=True)
class EvalResult:
    """Immutable evaluation outcome for a single task."""

    task_id: str
    status: RunStatus
    assertions: tuple[AssertionResult, ...] = ()
    duration_ms: float | None = None
    error: str | None = None
    output: str = ""
    prompt_tokens: int | None = None
    completion_tokens: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "task_id", _require_non_empty_str(self.task_id, "task_id"))
        object.__setattr__(self, "status", _require_run_status(self.status))
        object.__setattr__(
            self,
            "assertions",
            _coerce_items(self.assertions, AssertionResult, "assertions"),
        )
        object.__setattr__(
            self,
            "duration_ms",
            _require_optional_non_negative_float(self.duration_ms, "duration_ms"),
        )
        object.__setattr__(self, "error", _require_optional_str(self.error, "error"))
        object.__setattr__(self, "output", _require_str(self.output, "output"))
        object.__setattr__(
            self,
            "prompt_tokens",
            _require_optional_non_negative_int(self.prompt_tokens, "prompt_tokens"),
        )
        object.__setattr__(
            self,
            "completion_tokens",
            _require_optional_non_negative_int(self.completion_tokens, "completion_tokens"),
        )

    @property
    def passed(self) -> bool:
        """Return ``True`` iff ``status == 'completed'`` and all assertions pass.

        When ``assertions`` is empty and ``status == 'completed'``, this returns ``True``.
        """
        return self.status == "completed" and all(assertion.passed for assertion in self.assertions)

    @property
    def total_tokens(self) -> int | None:
        """Return ``prompt_tokens + completion_tokens`` when both are known, else ``None``."""
        if self.prompt_tokens is None or self.completion_tokens is None:
            return None
        return self.prompt_tokens + self.completion_tokens

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "task_id": self.task_id,
            "status": self.status,
            "passed": self.passed,
            "assertions": [assertion.to_dict() for assertion in self.assertions],
            "duration_ms": self.duration_ms,
            "error": self.error,
            "output": self.output,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True, slots=True)
class EvalReport:
    """Immutable report aggregating task evaluation results for a suite."""

    created_at: str
    schema_version: str = SCHEMA_VERSION
    suite_name: str = ""
    results: tuple[EvalResult, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "schema_version",
            _require_non_empty_str(self.schema_version, "schema_version"),
        )
        object.__setattr__(self, "suite_name", _require_str(self.suite_name, "suite_name"))
        object.__setattr__(
            self,
            "created_at",
            _require_non_empty_str(self.created_at, "created_at"),
        )
        object.__setattr__(
            self,
            "results",
            _coerce_items(self.results, EvalResult, "results"),
        )
        object.__setattr__(self, "metadata", _freeze_str_mapping(self.metadata, "metadata"))

    @property
    def total(self) -> int:
        """Return the total number of task results in this report."""
        return len(self.results)

    @property
    def passed(self) -> int:
        """Return the count of results whose run completed and all assertions passed."""
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> int:
        """Return the count of results with failed assertions or ``status == 'failed'``."""
        return sum(
            1
            for result in self.results
            if result.status == "failed" or (result.status == "completed" and not result.passed)
        )

    @property
    def errors(self) -> int:
        """Return the count of results with ``status == 'error'``."""
        return sum(1 for result in self.results if result.status == "error")

    @property
    def timeouts(self) -> int:
        """Return the count of results with ``status == 'timeout'``."""
        return sum(1 for result in self.results if result.status == "timeout")

    @property
    def pass_rate(self) -> float:
        """Return ``passed / total``, or ``0.0`` when the report has no results."""
        if self.total == 0:
            return 0.0
        return self.passed / self.total

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "schema_version": self.schema_version,
            "suite_name": self.suite_name,
            "created_at": self.created_at,
            "summary": {
                "total": self.total,
                "passed": self.passed,
                "failed": self.failed,
                "errors": self.errors,
                "timeouts": self.timeouts,
                "pass_rate": self.pass_rate,
            },
            "results": [result.to_dict() for result in self.results],
            "metadata": _thaw_mapping(self.metadata),
        }


_CONTRACT_TYPES: Final[tuple[type[Any], ...]] = (
    ToolCall,
    TrajectoryEvent,
    Task,
    AgentRun,
    AssertionResult,
    EvalResult,
    EvalReport,
)
