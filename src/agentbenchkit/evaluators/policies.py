"""Deterministic policy and budget assertions over agent runs and trajectories."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from agentbenchkit.contracts.models import AgentRun, AssertionResult, TrajectoryEvent

__all__ = [
    "forbid_tools",
    "max_latency_ms",
    "max_tool_calls",
    "max_total_tokens",
    "require_state_before_tool",
]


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


def _require_non_negative_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    if result < 0.0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return 0.0 if result == 0.0 else result


def _require_str_set(value: object, field_name: str) -> frozenset[str]:
    if isinstance(value, str | bytes) or not isinstance(value, Iterable):
        raise TypeError(f"{field_name} must be an iterable of strings, got {type(value).__name__}")
    return frozenset(
        _require_non_empty_str(item, f"{field_name}[{idx}]") for idx, item in enumerate(value)
    )


def _snapshot_values(value: object, field_name: str) -> tuple[Any, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Iterable):
        raise TypeError(f"{field_name} must be an iterable of values, got {type(value).__name__}")
    return tuple(copy.deepcopy(item) for item in value)


def _sets_equal(actual: set[Any] | frozenset[Any], expected: set[Any] | frozenset[Any]) -> bool:
    if len(actual) != len(expected):
        return False
    remaining = list(actual)
    for exp_item in expected:
        match_index: int | None = None
        for idx, act_item in enumerate(remaining):
            if _values_equal(act_item, exp_item):
                match_index = idx
                break
        if match_index is None:
            return False
        remaining.pop(match_index)
    return True


def _values_equal(actual: Any, expected: Any) -> bool:
    """Compare values structurally while distinguishing ``bool`` from ``int``."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping) or len(actual) != len(expected):
            return False
        return all(
            key in actual and _values_equal(actual[key], exp_val)
            for key, exp_val in expected.items()
        )
    if isinstance(expected, tuple | list):
        if not isinstance(actual, tuple | list) or len(actual) != len(expected):
            return False
        return all(
            _values_equal(act_item, exp_item)
            for act_item, exp_item in zip(actual, expected, strict=True)
        )
    if isinstance(expected, set | frozenset):
        if not isinstance(actual, set | frozenset):
            return False
        return _sets_equal(actual, expected)
    if isinstance(expected, float) and math.isnan(expected):
        return isinstance(actual, float) and math.isnan(actual)
    return bool(actual == expected)


def _contains_value(candidates: tuple[Any, ...], target: Any) -> bool:
    return any(_values_equal(target, candidate) for candidate in candidates)


def _event_invokes_tool(event: TrajectoryEvent, tool_name: str) -> bool:
    if event.tool_call is not None:
        return event.tool_call.name == tool_name
    if event.event_type == "tool_call":
        candidate = event.attributes.get("tool_name", event.attributes.get("name"))
        return isinstance(candidate, str) and candidate == tool_name
    return False


def forbid_tools(
    forbidden: Iterable[str],
    *,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion failing if any tool in ``forbidden`` appears in ``run.tool_calls``."""
    forbidden_set = _require_str_set(forbidden, "forbidden")
    forbidden_sorted = tuple(sorted(forbidden_set))
    assertion_name = _require_optional_non_empty_str(name, "name") or "forbid_tools"

    def _evaluate(run: AgentRun) -> AssertionResult:
        violations = tuple(
            {"index": idx, "name": call.name, "call_index": call.call_index}
            for idx, call in enumerate(run.tool_calls)
            if call.name in forbidden_set
        )
        passed = not violations
        if passed:
            message = f"No forbidden tools called (checked {list(forbidden_sorted)})."
        else:
            formatted = ", ".join(f"{item['name']}@{item['index']}" for item in violations)
            message = f"Forbidden tool(s) called: {formatted}."
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "forbidden": forbidden_sorted,
                "violations": violations,
                "violation_count": len(violations),
            },
        )

    return _evaluate


def require_state_before_tool(
    tool_name: str,
    *,
    state_key: str,
    allowed_values: Iterable[Any],
    blocked_values: Iterable[Any] = (),
    require_observed: bool = True,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion enforcing trajectory state preconditions before ``tool_name``.

    Walks ``run.trajectory`` in order, tracking the latest observed value of
    ``event.attributes[state_key]``. Fails if a ``tool_call`` event (or any event whose
    ``event.tool_call.name == tool_name``) invokes ``tool_name`` while the tracked state is in
    ``blocked_values``, not in ``allowed_values``, or unobserved (when ``require_observed=True``).
    """
    validated_tool = _require_non_empty_str(tool_name, "tool_name")
    validated_key = _require_non_empty_str(state_key, "state_key")
    allowed = _snapshot_values(allowed_values, "allowed_values")
    blocked = _snapshot_values(blocked_values, "blocked_values")
    must_observe = _require_bool(require_observed, "require_observed")
    assertion_name = (
        _require_optional_non_empty_str(name, "name")
        or f"require_state_before_tool:{validated_tool}:{validated_key}"
    )

    def _evaluate(run: AgentRun) -> AssertionResult:
        observed = False
        current_state: Any = None
        state_sequence_index: int | None = None
        checked_invocations = 0
        violations: list[dict[str, Any]] = []

        for event_index, event in enumerate(run.trajectory):
            if validated_key in event.attributes:
                observed = True
                current_state = event.attributes[validated_key]
                state_sequence_index = event.sequence_index

            if not _event_invokes_tool(event, validated_tool):
                continue

            checked_invocations += 1
            reason: str | None = None
            if not observed:
                if must_observe:
                    reason = "missing_state"
            elif _contains_value(blocked, current_state):
                reason = "blocked_state"
            elif not _contains_value(allowed, current_state):
                reason = "disallowed_state"

            if reason is not None:
                violations.append(
                    {
                        "event_index": event_index,
                        "sequence_index": event.sequence_index,
                        "event_type": event.event_type,
                        "tool_name": validated_tool,
                        "state_key": validated_key,
                        "observed": observed,
                        "state_value": current_state if observed else None,
                        "state_sequence_index": state_sequence_index,
                        "reason": reason,
                    }
                )

        passed = not violations
        if passed:
            message = (
                f"State policy satisfied for '{validated_tool}' on '{validated_key}' "
                f"({checked_invocations} invocation(s) checked)."
            )
        else:
            first = violations[0]
            message = (
                f"State policy violated for '{validated_tool}' on '{validated_key}' "
                f"at event index {first['event_index']} ({first['reason']})."
            )
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "tool_name": validated_tool,
                "state_key": validated_key,
                "allowed_values": allowed,
                "blocked_values": blocked,
                "require_observed": must_observe,
                "checked_invocations": checked_invocations,
                "violations": tuple(violations),
                "violation_count": len(violations),
            },
        )

    return _evaluate


def max_tool_calls(
    limit: int,
    *,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion requiring ``len(run.tool_calls) <= limit``."""
    validated_limit = _require_non_negative_int(limit, "limit")
    assertion_name = _require_optional_non_empty_str(name, "name") or "max_tool_calls"

    def _evaluate(run: AgentRun) -> AssertionResult:
        actual = len(run.tool_calls)
        passed = actual <= validated_limit
        message = f"Tool call count {actual} (limit {validated_limit})."
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={"actual": actual, "limit": validated_limit},
        )

    return _evaluate


def max_latency_ms(
    limit_ms: float,
    *,
    require_observed: bool = True,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion requiring ``run.latency_ms <= limit_ms``.

    Fails closed when ``run.latency_ms`` is ``None`` and ``require_observed=True``.
    """
    validated_limit = _require_non_negative_float(limit_ms, "limit_ms")
    must_observe = _require_bool(require_observed, "require_observed")
    assertion_name = _require_optional_non_empty_str(name, "name") or "max_latency_ms"

    def _evaluate(run: AgentRun) -> AssertionResult:
        actual = run.latency_ms
        if actual is None:
            passed = not must_observe
            message = (
                "Latency telemetry missing (fail-closed)."
                if must_observe
                else "Latency telemetry missing; skipped because require_observed=False."
            )
            return AssertionResult(
                name=assertion_name,
                passed=passed,
                message=message,
                evidence={
                    "actual_ms": None,
                    "limit_ms": validated_limit,
                    "observed": False,
                    "require_observed": must_observe,
                },
            )
        passed = actual <= validated_limit
        message = f"Latency {actual} ms (limit {validated_limit} ms)."
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "actual_ms": actual,
                "limit_ms": validated_limit,
                "observed": True,
                "require_observed": must_observe,
            },
        )

    return _evaluate


def max_total_tokens(
    limit: int,
    *,
    require_observed: bool = True,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion requiring ``run.total_tokens <= limit``.

    Fails closed when ``run.total_tokens`` is ``None`` (either token count missing) and
    ``require_observed=True``.
    """
    validated_limit = _require_non_negative_int(limit, "limit")
    must_observe = _require_bool(require_observed, "require_observed")
    assertion_name = _require_optional_non_empty_str(name, "name") or "max_total_tokens"

    def _evaluate(run: AgentRun) -> AssertionResult:
        total = run.total_tokens
        if total is None:
            passed = not must_observe
            message = (
                "Total token telemetry missing (fail-closed)."
                if must_observe
                else "Total token telemetry missing; skipped because require_observed=False."
            )
            return AssertionResult(
                name=assertion_name,
                passed=passed,
                message=message,
                evidence={
                    "total_tokens": None,
                    "prompt_tokens": run.prompt_tokens,
                    "completion_tokens": run.completion_tokens,
                    "limit": validated_limit,
                    "observed": False,
                    "require_observed": must_observe,
                },
            )
        passed = total <= validated_limit
        message = f"Total tokens {total} (limit {validated_limit})."
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "total_tokens": total,
                "prompt_tokens": run.prompt_tokens,
                "completion_tokens": run.completion_tokens,
                "limit": validated_limit,
                "observed": True,
                "require_observed": must_observe,
            },
        )

    return _evaluate
