"""Composable deterministic output assertions returning ``AssertionResult``."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from agentbenchkit.contracts import AgentRun, AssertionResult

__all__ = [
    "OutputEvaluator",
    "contains_text",
    "exact_match",
    "json_matches",
    "matches_regex",
]

OutputEvaluator = Callable[[AgentRun], AssertionResult]

_MAX_PREVIEW_LEN = 80


def _require_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string, got {type(value).__name__}")
    return value


def _require_non_empty_str(value: object, field_name: str) -> str:
    text = _require_str(value, field_name)
    if not text.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return text


def _resolve_name(name: str | None, default: str) -> str:
    if name is None:
        return default
    return _require_non_empty_str(name, "name")


def _require_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be a bool, got {type(value).__name__}")
    return value


def _require_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    return value


def _require_agent_run(run: object) -> AgentRun:
    if not isinstance(run, AgentRun):
        raise TypeError(f"run must be an AgentRun, got {type(run).__name__}")
    return run


def _truncate(text: str, max_len: int = _MAX_PREVIEW_LEN) -> str:
    if len(text) <= max_len:
        return text
    return f"{text[:max_len]}..."


def _preview(value: object, max_len: int = _MAX_PREVIEW_LEN) -> str:
    rendered = repr(value)
    return _truncate(rendered, max_len=max_len)


def _snapshot_value(value: Any, context: str) -> Any:
    if isinstance(value, Mapping):
        copied: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{context} keys must be strings, got {type(key).__name__}")
            copied[key] = _snapshot_value(item, f"{context}.{key}")
        return copied
    if isinstance(value, list | tuple):
        return [_snapshot_value(item, context) for item in value]
    return copy.deepcopy(value)


def _snapshot_mapping(value: object, field_name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{field_name} must be a mapping, got {type(value).__name__}")
    snapshot: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise TypeError(f"{field_name} keys must be strings, got {type(key).__name__}")
        snapshot[key] = _snapshot_value(item, f"{field_name}.{key}")
    return snapshot


def _find_json_mismatch(actual: Any, expected: Any, *, subset: bool, path: str = "$") -> str | None:
    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping):
            return f"at {path}: expected object, got {type(actual).__name__}"
        for key, expected_value in expected.items():
            child_path = f"{path}.{key}"
            if key not in actual:
                return f"at {child_path}: missing key"
            mismatch = _find_json_mismatch(
                actual[key],
                expected_value,
                subset=subset,
                path=child_path,
            )
            if mismatch is not None:
                return mismatch
        if not subset:
            extra_keys = sorted(set(actual) - set(expected))
            if extra_keys:
                preview = _truncate(", ".join(repr(key) for key in extra_keys))
                return f"at {path}: unexpected keys [{preview}]"
        return None

    if isinstance(expected, list):
        if not isinstance(actual, list):
            return f"at {path}: expected array, got {type(actual).__name__}"
        if len(actual) != len(expected):
            return f"at {path}: expected array length {len(expected)}, got {len(actual)}"
        for index, (actual_item, expected_item) in enumerate(zip(actual, expected, strict=True)):
            mismatch = _find_json_mismatch(
                actual_item,
                expected_item,
                subset=subset,
                path=f"{path}[{index}]",
            )
            if mismatch is not None:
                return mismatch
        return None

    if isinstance(expected, bool) or isinstance(actual, bool):
        if isinstance(expected, bool) and isinstance(actual, bool) and actual is expected:
            return None
        return (
            f"at {path}: expected {_preview(expected)} ({type(expected).__name__}), "
            f"got {_preview(actual)} ({type(actual).__name__})"
        )

    if expected is None:
        if actual is None:
            return None
        return f"at {path}: expected null, got {_preview(actual)}"

    if isinstance(expected, int | float) and isinstance(actual, int | float):
        if actual == expected:
            return None
        return f"at {path}: expected {_preview(expected)}, got {_preview(actual)}"

    if type(actual) is type(expected) and actual == expected:
        return None
    return (
        f"at {path}: expected {_preview(expected)} ({type(expected).__name__}), "
        f"got {_preview(actual)} ({type(actual).__name__})"
    )


def exact_match(
    expected: str,
    *,
    case_sensitive: bool = True,
    strip: bool = False,
    name: str | None = None,
) -> OutputEvaluator:
    """Return an evaluator asserting that ``run.output`` equals ``expected``."""
    expected_text = _require_str(expected, "expected")
    is_case_sensitive = _require_bool(case_sensitive, "case_sensitive")
    should_strip = _require_bool(strip, "strip")
    assertion_name = _resolve_name(name, "exact_match")

    normalized_expected = expected_text.strip() if should_strip else expected_text
    comparable_expected = (
        normalized_expected if is_case_sensitive else normalized_expected.casefold()
    )

    def evaluate(run: AgentRun) -> AssertionResult:
        validated_run = _require_agent_run(run)
        normalized_actual = validated_run.output.strip() if should_strip else validated_run.output
        comparable_actual = normalized_actual if is_case_sensitive else normalized_actual.casefold()
        passed = comparable_actual == comparable_expected
        message = (
            "output matches expected text"
            if passed
            else f"expected {_preview(normalized_expected)}, got {_preview(normalized_actual)}"
        )
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            score=1.0 if passed else 0.0,
            evidence={
                "case_sensitive": is_case_sensitive,
                "strip": should_strip,
                "expected_length": len(normalized_expected),
                "actual_length": len(normalized_actual),
            },
        )

    return evaluate


def contains_text(
    substring: str,
    *,
    case_sensitive: bool = True,
    name: str | None = None,
) -> OutputEvaluator:
    """Return an evaluator asserting that ``run.output`` contains ``substring``."""
    target = _require_str(substring, "substring")
    if target == "":
        raise ValueError("substring must be a non-empty string")
    is_case_sensitive = _require_bool(case_sensitive, "case_sensitive")
    assertion_name = _resolve_name(name, "contains_text")

    comparable_target = target if is_case_sensitive else target.casefold()

    def evaluate(run: AgentRun) -> AssertionResult:
        validated_run = _require_agent_run(run)
        comparable_output = (
            validated_run.output if is_case_sensitive else validated_run.output.casefold()
        )
        passed = comparable_target in comparable_output
        message = (
            f"output contains {_preview(target)}"
            if passed
            else f"output does not contain {_preview(target)}"
        )
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            score=1.0 if passed else 0.0,
            evidence={
                "substring": _truncate(target),
                "case_sensitive": is_case_sensitive,
                "output_length": len(validated_run.output),
            },
        )

    return evaluate


def matches_regex(
    pattern: str,
    *,
    flags: int = 0,
    name: str | None = None,
) -> OutputEvaluator:
    """Return an evaluator asserting that ``run.output`` matches ``pattern``."""
    raw_pattern = _require_str(pattern, "pattern")
    regex_flags = _require_int(flags, "flags")
    assertion_name = _resolve_name(name, "matches_regex")

    try:
        compiled = re.compile(raw_pattern, regex_flags)
    except re.error as exc:
        raise ValueError(f"invalid regex pattern {_preview(raw_pattern)}: {exc}") from exc

    def evaluate(run: AgentRun) -> AssertionResult:
        validated_run = _require_agent_run(run)
        match = compiled.search(validated_run.output)
        passed = match is not None
        if match is not None:
            message = f"output matches pattern {_preview(raw_pattern)}"
            evidence: dict[str, Any] = {
                "pattern": _truncate(raw_pattern),
                "flags": regex_flags,
                "matched": _truncate(match.group(0)),
            }
        else:
            message = f"output does not match pattern {_preview(raw_pattern)}"
            evidence = {
                "pattern": _truncate(raw_pattern),
                "flags": regex_flags,
                "output_length": len(validated_run.output),
            }
        return AssertionResult(
            name=assertion_name,
            passed=passed,
            message=message,
            score=1.0 if passed else 0.0,
            evidence=evidence,
        )

    return evaluate


def json_matches(
    expected: Mapping[str, Any],
    *,
    subset: bool = True,
    name: str | None = None,
) -> OutputEvaluator:
    """Return an evaluator asserting that ``run.output`` is JSON matching ``expected``."""
    expected_snapshot = _snapshot_mapping(expected, "expected")
    is_subset = _require_bool(subset, "subset")
    assertion_name = _resolve_name(name, "json_matches")

    def evaluate(run: AgentRun) -> AssertionResult:
        validated_run = _require_agent_run(run)
        try:
            parsed = json.loads(validated_run.output)
        except json.JSONDecodeError as exc:
            return AssertionResult(
                name=assertion_name,
                passed=False,
                message=f"output is not valid JSON: {exc.msg} (line {exc.lineno}, col {exc.colno})",
                score=0.0,
                evidence={
                    "subset": is_subset,
                    "error": "invalid_json",
                    "output_length": len(validated_run.output),
                },
            )

        if not isinstance(parsed, dict):
            return AssertionResult(
                name=assertion_name,
                passed=False,
                message=f"expected JSON object, got {type(parsed).__name__}",
                score=0.0,
                evidence={
                    "subset": is_subset,
                    "error": "not_object",
                    "actual_type": type(parsed).__name__,
                },
            )

        mismatch = _find_json_mismatch(parsed, expected_snapshot, subset=is_subset)
        if mismatch is None:
            message = (
                "JSON output contains expected subset"
                if is_subset
                else "JSON output matches expected object"
            )
            return AssertionResult(
                name=assertion_name,
                passed=True,
                message=message,
                score=1.0,
                evidence={"subset": is_subset},
            )
        return AssertionResult(
            name=assertion_name,
            passed=False,
            message=mismatch,
            score=0.0,
            evidence={"subset": is_subset, "mismatch": mismatch},
        )

    return evaluate
