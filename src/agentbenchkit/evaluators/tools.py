"""Deterministic assertions over agent tool-call records."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from agentbenchkit.contracts.models import AgentRun, AssertionResult

__all__ = ["tool_called", "tool_order"]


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


def _require_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return value


def _require_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be a bool, got {type(value).__name__}")
    return value


def _snapshot_expected_args(expected_args: object) -> dict[str, Any] | None:
    if expected_args is None:
        return None
    if not isinstance(expected_args, Mapping):
        raise TypeError(f"expected_args must be a mapping, got {type(expected_args).__name__}")
    snapshot: dict[str, Any] = {}
    for key, value in expected_args.items():
        if not isinstance(key, str):
            raise TypeError(f"expected_args keys must be strings, got {type(key).__name__}")
        snapshot[key] = copy.deepcopy(value)
    return snapshot


def _require_str_sequence(value: object, field_name: str) -> tuple[str, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise TypeError(f"{field_name} must be a sequence of strings, got {type(value).__name__}")
    return tuple(
        _require_non_empty_str(item, f"{field_name}[{idx}]") for idx, item in enumerate(value)
    )


def _sets_match(actual: set[Any] | frozenset[Any], expected: set[Any] | frozenset[Any]) -> bool:
    if len(actual) != len(expected):
        return False
    remaining = list(actual)
    for exp_item in expected:
        match_index: int | None = None
        for idx, act_item in enumerate(remaining):
            if _values_match(act_item, exp_item):
                match_index = idx
                break
        if match_index is None:
            return False
        remaining.pop(match_index)
    return True


def _values_match(actual: Any, expected: Any) -> bool:
    """Match ``actual`` against ``expected`` recursively, distinguishing ``bool`` from ``int``."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping):
            return False
        return all(
            key in actual and _values_match(actual[key], exp_val)
            for key, exp_val in expected.items()
        )
    if isinstance(expected, tuple | list):
        if not isinstance(actual, tuple | list) or len(actual) != len(expected):
            return False
        return all(
            _values_match(act_item, exp_item)
            for act_item, exp_item in zip(actual, expected, strict=True)
        )
    if isinstance(expected, set | frozenset):
        if not isinstance(actual, set | frozenset):
            return False
        return _sets_match(actual, expected)
    if isinstance(expected, float) and math.isnan(expected):
        return isinstance(actual, float) and math.isnan(actual)
    return bool(actual == expected)


def _match_subsequence(
    actual: tuple[str, ...], expected: tuple[str, ...]
) -> tuple[int, ...] | None:
    if not expected:
        return ()
    matched: list[int] = []
    target_idx = 0
    for actual_idx, tool_name in enumerate(actual):
        if tool_name == expected[target_idx]:
            matched.append(actual_idx)
            target_idx += 1
            if target_idx == len(expected):
                return tuple(matched)
    return None


def _match_contiguous_slice(
    actual: tuple[str, ...], expected: tuple[str, ...]
) -> tuple[int, ...] | None:
    if not expected:
        return ()
    span = len(expected)
    for start in range(len(actual) - span + 1):
        if actual[start : start + span] == expected:
            return tuple(range(start, start + span))
    return None


def tool_called(
    tool_name: str,
    *,
    min_calls: int = 1,
    max_calls: int | None = None,
    expected_args: Mapping[str, Any] | None = None,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion checking call counts for ``tool_name`` (with optional arg matching).

    ``expected_args`` is matched as a recursive subset of each call's ``arguments`` mapping.
    Boolean values are strictly distinguished from integers (e.g. ``True`` does not match ``1``).
    """
    validated_tool_name = _require_non_empty_str(tool_name, "tool_name")
    validated_min = _require_non_negative_int(min_calls, "min_calls")
    validated_max = None if max_calls is None else _require_non_negative_int(max_calls, "max_calls")
    if validated_max is not None and validated_max < validated_min:
        raise ValueError(f"max_calls ({validated_max}) must be >= min_calls ({validated_min})")
    args_snapshot = _snapshot_expected_args(expected_args)
    assertion_name = (
        _require_optional_non_empty_str(name, "name") or f"tool_called:{validated_tool_name}"
    )

    def _evaluate(run: AgentRun) -> AssertionResult:
        name_indices = [
            idx for idx, call in enumerate(run.tool_calls) if call.name == validated_tool_name
        ]
        if args_snapshot is not None:
            matching_indices = tuple(
                idx
                for idx in name_indices
                if _values_match(run.tool_calls[idx].arguments, args_snapshot)
            )
        else:
            matching_indices = tuple(name_indices)

        count = len(matching_indices)
        passed = count >= validated_min and (validated_max is None or count <= validated_max)

        bounds = (
            f">= {validated_min}"
            if validated_max is None
            else f"between {validated_min} and {validated_max}"
        )
        qualifier = " matching expected_args" if args_snapshot is not None else ""
        message = (
            f"Tool '{validated_tool_name}' called {count} time(s){qualifier} (expected {bounds})."
        )
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "tool_name": validated_tool_name,
                "min_calls": validated_min,
                "max_calls": validated_max,
                "matching_count": count,
                "matching_indices": matching_indices,
                "name_match_count": len(name_indices),
                "expected_args": args_snapshot,
            },
        )

    return _evaluate


def tool_order(
    expected_sequence: Sequence[str],
    *,
    strict_adjacent: bool = False,
    name: str | None = None,
) -> Callable[[AgentRun], AssertionResult]:
    """Build an assertion verifying tool call ordering in ``run.tool_calls``.

    When ``strict_adjacent=False`` (default), ``expected_sequence`` must appear as an ordered
    subsequence. When ``strict_adjacent=True``, it must appear as a contiguous slice.
    """
    expected = _require_str_sequence(expected_sequence, "expected_sequence")
    adjacent = _require_bool(strict_adjacent, "strict_adjacent")
    default_name = "tool_order_adjacent" if adjacent else "tool_order"
    assertion_name = _require_optional_non_empty_str(name, "name") or default_name

    def _evaluate(run: AgentRun) -> AssertionResult:
        actual = tuple(call.name for call in run.tool_calls)
        matched_indices = (
            _match_contiguous_slice(actual, expected)
            if adjacent
            else _match_subsequence(actual, expected)
        )
        passed = matched_indices is not None
        mode = "contiguous slice" if adjacent else "ordered subsequence"
        if passed:
            message = f"Tool sequence matched {list(expected)} as {mode}."
        else:
            message = f"Tool sequence {list(actual)} did not contain {list(expected)} as {mode}."
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            evidence={
                "expected_sequence": expected,
                "actual_sequence": actual,
                "strict_adjacent": adjacent,
                "matched_indices": matched_indices,
            },
        )

    return _evaluate
