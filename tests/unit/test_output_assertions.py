"""Unit tests for deterministic output assertion evaluators."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from agentbenchkit.contracts import AgentRun, AssertionResult
from agentbenchkit.evaluators import (
    OutputEvaluator,
    contains_text,
    exact_match,
    json_matches,
    matches_regex,
)


def _make_run(output: str) -> AgentRun:
    return AgentRun(task_id="task-1", output=output)


def test_exact_match_default_and_options() -> None:
    evaluator: OutputEvaluator = exact_match("Hello World")
    passed = evaluator(_make_run("Hello World"))
    assert isinstance(passed, AssertionResult)
    assert passed.passed is True
    assert passed.name == "exact_match"
    assert passed.score == 1.0

    failed_case = evaluator(_make_run("hello world"))
    assert failed_case.passed is False
    assert failed_case.score == 0.0

    insensitive = exact_match("Hello World", case_sensitive=False, strip=True, name="greeting")
    res = insensitive(_make_run("  hello world\n"))
    assert res.passed is True
    assert res.name == "greeting"

    empty_match = exact_match("")
    assert empty_match(_make_run("")).passed is True
    assert empty_match(_make_run(" ")).passed is False


def test_exact_match_truncates_large_outputs_in_message() -> None:
    huge = "a" * 500
    result = exact_match("expected")(_make_run(huge))
    assert result.passed is False
    assert len(result.message) < 200


def test_contains_text_behaviour_and_validation() -> None:
    evaluator = contains_text("status: OK")
    assert evaluator(_make_run("Result -> status: OK!")).passed is True
    assert evaluator(_make_run("Result -> status: ok!")).passed is False

    ci_eval = contains_text("status: OK", case_sensitive=False, name="has_ok")
    res = ci_eval(_make_run("Result -> STATUS: ok!"))
    assert res.passed is True
    assert res.name == "has_ok"

    assert contains_text(" ")(_make_run("two words")).passed is True

    with pytest.raises(ValueError, match="non-empty"):
        contains_text("")

    with pytest.raises(TypeError, match="string"):
        contains_text(123)  # type: ignore[arg-type]


def test_matches_regex_behaviour_flags_and_eager_validation() -> None:
    evaluator = matches_regex(r"ticket-\d+")
    passed = evaluator(_make_run("Created ticket-42 successfully"))
    assert passed.passed is True
    assert passed.evidence["matched"] == "ticket-42"

    huge = "x" * 1000
    failed = evaluator(_make_run(huge))
    assert failed.passed is False
    assert huge not in failed.message
    assert failed.evidence["output_length"] == 1000

    flagged = matches_regex(r"^summary:\s+done$", flags=re.IGNORECASE | re.MULTILINE)
    assert flagged(_make_run("Header\nSUMMARY: DONE\nFooter")).passed is True

    with pytest.raises(ValueError, match="invalid regex pattern"):
        matches_regex(r"[unclosed")

    with pytest.raises(TypeError, match="int"):
        matches_regex(r"abc", flags=True)


def test_json_matches_subset_and_exact_nested() -> None:
    payload: dict[str, Any] = {
        "status": "ok",
        "meta": {"version": 2, "region": "us-east"},
        "items": [{"id": 1, "label": "a", "extra": True}],
        "extra_root": "ignored-in-subset",
    }
    raw = json.dumps(payload)

    subset_eval = json_matches(
        {
            "status": "ok",
            "meta": {"version": 2},
            "items": [{"id": 1, "label": "a"}],
        },
        subset=True,
    )
    assert subset_eval(_make_run(raw)).passed is True

    exact_eval = json_matches(
        {
            "status": "ok",
            "meta": {"version": 2, "region": "us-east"},
            "items": [{"id": 1, "label": "a", "extra": True}],
            "extra_root": "ignored-in-subset",
        },
        subset=False,
    )
    assert exact_eval(_make_run(raw)).passed is True

    missing_extra = json_matches({"status": "ok"}, subset=False)(_make_run(raw))
    assert missing_extra.passed is False
    assert "unexpected keys" in missing_extra.message

    missing_nested = json_matches({"meta": {"owner": "ops"}}, subset=True)(_make_run(raw))
    assert missing_nested.passed is False
    assert "$.meta.owner" in missing_nested.message

    wrong_len = json_matches({"items": []}, subset=True)(_make_run(raw))
    assert wrong_len.passed is False
    assert "array length" in wrong_len.message


def test_json_matches_distinguishes_bool_from_int() -> None:
    bool_expected = json_matches({"flag": True, "count": 1})

    assert bool_expected(_make_run('{"flag": true, "count": 1}')).passed is True
    assert bool_expected(_make_run('{"flag": 1, "count": 1}')).passed is False
    assert bool_expected(_make_run('{"flag": true, "count": true}')).passed is False
    assert bool_expected(_make_run('{"flag": false, "count": 0}')).passed is False

    zero_expected = json_matches({"count": 0})
    assert zero_expected(_make_run('{"count": false}')).passed is False
    assert zero_expected(_make_run('{"count": 0}')).passed is True


def test_json_matches_handles_invalid_and_non_object_json() -> None:
    evaluator = json_matches({"a": 1})

    invalid = evaluator(_make_run("{not valid json"))
    assert invalid.passed is False
    assert invalid.score == 0.0
    assert invalid.evidence["error"] == "invalid_json"

    for raw in ("[1, 2, 3]", '"text"', "42", "true", "null"):
        result = evaluator(_make_run(raw))
        assert result.passed is False
        assert result.evidence["error"] == "not_object"


def test_json_matches_snapshots_expected_mapping() -> None:
    expected: dict[str, Any] = {"nested": {"k": "v"}}
    evaluator = json_matches(expected)
    expected["nested"]["k"] = "mutated"

    assert evaluator(_make_run('{"nested": {"k": "v"}}')).passed is True
    assert evaluator(_make_run('{"nested": {"k": "mutated"}}')).passed is False


def test_evaluators_validate_run_and_name_arguments() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        exact_match("x", name="   ")

    with pytest.raises(TypeError, match="mapping"):
        json_matches(["not", "a", "mapping"])  # type: ignore[arg-type]

    evaluator = exact_match("x")
    with pytest.raises(TypeError, match="AgentRun"):
        evaluator("x")  # type: ignore[arg-type]
