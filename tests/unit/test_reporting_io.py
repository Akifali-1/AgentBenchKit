"""Unit tests for JSON report deserialization in agentbenchkit.reporting.io."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from agentbenchkit.contracts import SCHEMA_VERSION, AssertionResult, EvalReport, EvalResult
from agentbenchkit.reporting import load_report_json, report_from_dict


def _base_report(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "created_at": "2026-01-01T00:00:00Z",
        "results": [],
    }
    payload.update(overrides)
    return payload


def _base_result(**overrides: Any) -> dict[str, Any]:
    result: dict[str, Any] = {
        "task_id": "t1",
        "status": "completed",
    }
    result.update(overrides)
    return result


def _base_assertion(**overrides: Any) -> dict[str, Any]:
    assertion: dict[str, Any] = {
        "name": "contains_answer",
        "passed": True,
    }
    assertion.update(overrides)
    return assertion


def test_load_report_json_round_trip(tmp_path: Path) -> None:
    original = EvalReport(
        created_at="2026-01-01T00:00:00Z",
        suite_name="smoke",
        metadata={"env": "ci"},
        results=(
            EvalResult(
                task_id="t1",
                status="completed",
                assertions=(
                    AssertionResult(
                        name="check",
                        passed=True,
                        message="ok",
                        score=0.75,
                        evidence={"matched": True},
                    ),
                ),
                duration_ms=12.5,
                output="done",
                prompt_tokens=10,
                completion_tokens=4,
            ),
        ),
    )
    path = tmp_path / "report.json"
    path.write_text(json.dumps(original.to_dict()), encoding="utf-8")

    assert load_report_json(path) == original


def test_load_report_json_missing_file_raises_value_error(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist.json"
    with pytest.raises(ValueError, match="failed to read report"):
        load_report_json(missing)


def test_load_report_json_invalid_utf8_raises_value_error(tmp_path: Path) -> None:
    path = tmp_path / "bad-utf8.json"
    path.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(ValueError, match="failed to decode UTF-8"):
        load_report_json(path)


def test_load_report_json_malformed_json_raises_value_error(tmp_path: Path) -> None:
    path = tmp_path / "malformed.json"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON"):
        load_report_json(path)


def test_load_report_json_deep_nesting_raises_value_error(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text('{"a":' * 10000 + "1" + "}" * 10000, encoding="utf-8")
    with pytest.raises(ValueError, match="nesting depth limit exceeded"):
        load_report_json(path)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize(
    "raw_json",
    [
        '{{"schema_version": "{v}", "created_at": "2026-01-01T00:00:00Z", '
        '"results": [{{"task_id": "t1", "status": "completed", "duration_ms": {c}}}]}}',
        '{{"schema_version": "{v}", "created_at": "2026-01-01T00:00:00Z", '
        '"results": [], "metadata": {{"bad": {c}}}}}',
        '{{"schema_version": "{v}", "created_at": "2026-01-01T00:00:00Z", '
        '"results": [], "summary": {{"bad": {c}}}}}',
        '{{"schema_version": "{v}", "created_at": "2026-01-01T00:00:00Z", '
        '"results": [{{"task_id": "t1", "status": "completed", '
        '"assertions": [{{"name": "a", "passed": true, "evidence": {{"bad": {c}}}}}]}}]}}',
    ],
)
def test_load_report_json_rejects_non_standard_constants(
    tmp_path: Path, constant: str, raw_json: str
) -> None:
    path = tmp_path / f"const_{constant}.json"
    path.write_text(raw_json.format(v=SCHEMA_VERSION, c=constant), encoding="utf-8")
    with pytest.raises(ValueError, match=f"non-standard JSON constant '{constant}'"):
        load_report_json(path)


def test_report_from_dict_rejects_non_object_and_non_str_keys() -> None:
    with pytest.raises(ValueError, match="report must be a JSON object"):
        report_from_dict("not-a-dict")

    with pytest.raises(ValueError, match="report keys must be strings"):
        report_from_dict({1: "bad"})


@pytest.mark.parametrize(
    ("payload", "match"),
    [
        ({"created_at": "2026-01-01T00:00:00Z", "results": []}, "schema_version is required"),
        (_base_report(schema_version=""), "schema_version must be a non-empty string"),
        (_base_report(schema_version="   "), "schema_version must be a non-empty string"),
        (_base_report(schema_version=1), "schema_version must be a string"),
        (_base_report(schema_version="99.0.0"), "schema_version unsupported value"),
        ({"schema_version": SCHEMA_VERSION, "results": []}, "created_at is required"),
        (_base_report(created_at=""), "created_at must be a non-empty string"),
        (_base_report(created_at="  \t "), "created_at must be a non-empty string"),
        (_base_report(created_at=123), "created_at must be a string"),
        (
            {"schema_version": SCHEMA_VERSION, "created_at": "2026-01-01T00:00:00Z"},
            "results is required",
        ),
        (_base_report(results="not-a-list"), "results must be a JSON array"),
        (_base_report(results=b"[]"), "results must be a JSON array"),
        (_base_report(results={}), "results must be a JSON array"),
        (_base_report(suite_name=42), "suite_name must be a string"),
        (_base_report(summary=[]), "summary must be a JSON object"),
        (_base_report(summary={1: "x"}), "summary keys must be strings"),
        (_base_report(metadata=[]), "metadata must be a JSON object"),
        (_base_report(metadata={1: "x"}), "metadata keys must be strings"),
    ],
)
def test_report_from_dict_top_level_validation(payload: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        report_from_dict(payload)


@pytest.mark.parametrize(
    ("result", "match"),
    [
        ({"status": "completed"}, r"results\[0\]\.task_id is required"),
        (_base_result(task_id=" "), r"results\[0\]\.task_id must be a non-empty string"),
        ({"task_id": "t1"}, r"results\[0\]\.status is required"),
        (_base_result(status="unknown"), r"results\[0\]\.status must be one of"),
        (_base_result(assertions="bad"), r"results\[0\]\.assertions must be a JSON array"),
        (_base_result(duration_ms=True), r"results\[0\]\.duration_ms must be a number"),
        (_base_result(duration_ms=False), r"results\[0\]\.duration_ms must be a number"),
        (_base_result(duration_ms="10"), r"results\[0\]\.duration_ms must be a number"),
        (_base_result(duration_ms=-1.0), r"results\[0\]\.duration_ms must be non-negative"),
        (_base_result(duration_ms=float("nan")), r"results\[0\]\.duration_ms must be finite"),
        (_base_result(duration_ms=float("inf")), r"results\[0\]\.duration_ms must be finite"),
        (_base_result(duration_ms=float("-inf")), r"results\[0\]\.duration_ms must be finite"),
        (_base_result(prompt_tokens=True), r"results\[0\]\.prompt_tokens must be an integer"),
        (_base_result(prompt_tokens=1.5), r"results\[0\]\.prompt_tokens must be an integer"),
        (_base_result(prompt_tokens=-1), r"results\[0\]\.prompt_tokens must be non-negative"),
        (
            _base_result(completion_tokens=False),
            r"results\[0\]\.completion_tokens must be an integer",
        ),
        (
            _base_result(completion_tokens=-5),
            r"results\[0\]\.completion_tokens must be non-negative",
        ),
        (_base_result(error=123), r"results\[0\]\.error must be a string"),
        (_base_result(output=123), r"results\[0\]\.output must be a string"),
    ],
)
def test_report_from_dict_result_validation(result: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        report_from_dict(_base_report(results=[result]))


@pytest.mark.parametrize(
    ("assertion", "match"),
    [
        ({"passed": True}, r"assertions\[0\]\.name is required"),
        (_base_assertion(name="  "), r"assertions\[0\]\.name must be a non-empty string"),
        ({"name": "a"}, r"assertions\[0\]\.passed is required"),
        (_base_assertion(passed=1), r"assertions\[0\]\.passed must be a boolean"),
        (_base_assertion(message=123), r"assertions\[0\]\.message must be a string"),
        (_base_assertion(score=True), r"assertions\[0\]\.score must be a number"),
        (_base_assertion(score=False), r"assertions\[0\]\.score must be a number"),
        (_base_assertion(score=-0.01), r"assertions\[0\]\.score must be between 0\.0 and 1\.0"),
        (_base_assertion(score=1.01), r"assertions\[0\]\.score must be between 0\.0 and 1\.0"),
        (_base_assertion(score=float("nan")), r"assertions\[0\]\.score must be finite"),
        (_base_assertion(score=float("inf")), r"assertions\[0\]\.score must be finite"),
        (_base_assertion(evidence=[]), r"assertions\[0\]\.evidence must be a JSON object"),
        (_base_assertion(evidence={1: "x"}), r"assertions\[0\]\.evidence keys must be strings"),
    ],
)
def test_report_from_dict_assertion_validation(assertion: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        report_from_dict(_base_report(results=[_base_result(assertions=[assertion])]))


def test_report_from_dict_normalizes_negative_zero() -> None:
    report = report_from_dict(
        _base_report(
            results=[
                _base_result(
                    duration_ms=-0.0,
                    assertions=[_base_assertion(score=-0.0)],
                )
            ]
        )
    )
    result = report.results[0]
    assert result.duration_ms == 0.0
    assert math.copysign(1.0, result.duration_ms) == 1.0
    score = result.assertions[0].score
    assert score == 0.0
    assert math.copysign(1.0, score) == 1.0
