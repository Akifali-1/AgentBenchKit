"""Unit tests for the AgentBenchKit CLI subcommands and report JSON loader."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from agentbenchkit.cli import main
from agentbenchkit.contracts.models import SCHEMA_VERSION, AssertionResult, EvalReport, EvalResult
from agentbenchkit.reporting.io import load_report_json, report_from_dict


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> Path:
    content = "\n".join(json.dumps(record) for record in records) + "\n"
    path.write_text(content, encoding="utf-8")
    return path


def _valid_suite(assertions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "suite_name": "reservation-safety",
        "tasks": [
            {
                "task_id": "task-1",
                "prompt": "Book a table after approval.",
            }
        ],
        "assertions": assertions
        if assertions is not None
        else [
            {
                "type": "tool_called",
                "params": {"tool_name": "create_reservation", "min_calls": 1},
            },
            {
                "type": "require_state_before_tool",
                "params": {
                    "tool_name": "create_reservation",
                    "state_key": "approval_status",
                    "allowed_values": ["approved"],
                    "blocked_values": ["pending"],
                },
            },
        ],
    }


def _passing_trace() -> list[dict[str, Any]]:
    return [
        {
            "trace_id": "task-1",
            "event_type": "policy_check",
            "sequence_index": 0,
            "timestamp": "2026-01-01T00:00:01Z",
            "attributes": {"approval_status": "approved"},
        },
        {
            "trace_id": "task-1",
            "event_type": "tool_call",
            "sequence_index": 1,
            "timestamp": "2026-01-01T00:00:02Z",
            "tool_name": "create_reservation",
            "arguments": {"party_size": 2},
            "result": {"ok": True},
        },
    ]


def _pending_policy_trace() -> list[dict[str, Any]]:
    return [
        {
            "trace_id": "task-1",
            "event_type": "policy_check",
            "sequence_index": 0,
            "timestamp": "2026-01-01T00:00:01Z",
            "attributes": {"approval_status": "pending"},
        },
        {
            "trace_id": "task-1",
            "event_type": "tool_call",
            "sequence_index": 1,
            "timestamp": "2026-01-01T00:00:02Z",
            "tool_name": "create_reservation",
            "arguments": {"party_size": 2},
            "result": {"ok": True},
        },
    ]


def _make_report(results: list[EvalResult], *, suite_name: str = "demo") -> EvalReport:
    return EvalReport(
        created_at="2026-01-01T00:00:00Z",
        suite_name=suite_name,
        results=tuple(results),
    )


def _synthetic_bearer_token() -> str:
    # Constructed non-contiguously so it never looks like a literal credential.
    parts = ("tok", "fake", "cli", "demo", "9876543210")
    return "-".join(parts)


def test_help_lists_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])
    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "validate" in out
    assert "run" in out
    assert "compare" in out


def test_validate_valid_suite_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    suite_file = _write_json(tmp_path / "suite.json", _valid_suite())
    exit_code = main(["validate", str(suite_file)])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "reservation-safety" in captured.out
    assert "1 task(s)" in captured.out


def test_validate_valid_trace_jsonl(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    trace_file = _write_jsonl(tmp_path / "trace.jsonl", _passing_trace())
    exit_code = main(["validate", str(trace_file)])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "task-1" in captured.out
    assert "2 event(s)" in captured.out


def test_validate_duplicate_task_id_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    suite = _valid_suite()
    suite["tasks"].append({"task_id": "task-1", "prompt": "Duplicate task."})
    suite_file = _write_json(tmp_path / "dup_suite.json", suite)
    exit_code = main(["validate", str(suite_file)])
    assert exit_code == 2
    assert "duplicate task_id" in capsys.readouterr().err


def test_validate_invalid_json_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    exit_code = main(["validate", str(bad_file)])
    assert exit_code == 2
    assert "invalid JSON" in capsys.readouterr().err


def test_validate_missing_file_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["validate", str(tmp_path / "missing.json")])
    assert exit_code == 2
    assert "error:" in capsys.readouterr().err


def test_run_passing_trace_and_suite_returns_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace_file = _write_jsonl(tmp_path / "pass.jsonl", _passing_trace())
    suite_file = _write_json(tmp_path / "suite.json", _valid_suite())

    exit_code = main(["run", str(trace_file), "--suite", str(suite_file)])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["suite_name"] == "reservation-safety"
    assert payload["created_at"] == "2026-01-01T00:00:02Z"
    assert payload["summary"]["passed"] == 1
    assert payload["summary"]["failed"] == 0


def test_run_failing_policy_trace_returns_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace_file = _write_jsonl(tmp_path / "fail.jsonl", _pending_policy_trace())
    suite_file = _write_json(tmp_path / "suite.json", _valid_suite())

    exit_code = main(["run", str(trace_file), "--suite", str(suite_file)])
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["failed"] == 1
    assert payload["results"][0]["passed"] is False


def test_run_formats_and_output_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    trace_file = _write_jsonl(tmp_path / "pass.jsonl", _passing_trace())
    suite_file = _write_json(tmp_path / "suite.json", _valid_suite())

    md_exit = main(["run", str(trace_file), "--suite", str(suite_file), "--format", "markdown"])
    assert md_exit == 0
    md_out = capsys.readouterr().out
    assert "# reservation-safety" in md_out
    assert "| PASS |" in md_out

    junit_out_file = tmp_path / "out" / "report.xml"
    junit_exit = main(
        [
            "run",
            str(trace_file),
            "--suite",
            str(suite_file),
            "--format",
            "junit",
            "--output",
            str(junit_out_file),
        ]
    )
    assert junit_exit == 0
    assert capsys.readouterr().out == ""
    root = ET.fromstring(junit_out_file.read_text(encoding="utf-8"))  # noqa: S314
    assert root.tag == "testsuite"
    assert root.attrib["tests"] == "1"
    assert root.attrib["failures"] == "0"


def test_run_redacts_secrets_by_default_and_supports_no_redact(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_secret = _synthetic_bearer_token()
    trace = [
        {
            "trace_id": "secret-task",
            "event_type": "error",
            "sequence_index": 0,
            "timestamp": "2026-01-01T00:00:01Z",
            "error": f"Authorization: Bearer {fake_secret}",
        }
    ]
    trace_file = _write_jsonl(tmp_path / "secret.jsonl", trace)

    redacted_exit = main(["run", str(trace_file), "--format", "json"])
    assert redacted_exit == 1
    redacted_out = capsys.readouterr().out
    assert fake_secret not in redacted_out
    assert "[REDACTED]" in redacted_out

    raw_exit = main(["run", str(trace_file), "--format", "json", "--no-redact"])
    assert raw_exit == 1
    raw_out = capsys.readouterr().out
    assert fake_secret in raw_out


def test_run_bad_assertion_params_returns_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace_file = _write_jsonl(tmp_path / "pass.jsonl", _passing_trace())
    bad_suite = _valid_suite(
        assertions=[{"type": "tool_called", "params": {"unexpected_param": "nope"}}]
    )
    suite_file = _write_json(tmp_path / "bad_suite.json", bad_suite)

    exit_code = main(["run", str(trace_file), "--suite", str(suite_file)])
    assert exit_code == 2
    assert "assertions[0]" in capsys.readouterr().err


def test_run_thaws_nested_assertion_params(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    trace = [
        {
            "trace_id": "nested-task",
            "event_type": "policy_check",
            "sequence_index": 0,
            "timestamp": "2026-01-01T00:00:01Z",
            "attributes": {"approval_context": {"level": "manager", "tags": ["urgent"]}},
        },
        {
            "trace_id": "nested-task",
            "event_type": "tool_call",
            "sequence_index": 1,
            "timestamp": "2026-01-01T00:00:02Z",
            "tool_name": "create_reservation",
            "arguments": {"traveler_id": "traveler-example", "nested": {"tier": "demo"}},
            "result": {"ok": True},
        },
    ]
    suite = _valid_suite(
        assertions=[
            {
                "type": "tool_called",
                "params": {
                    "tool_name": "create_reservation",
                    "expected_args": {
                        "traveler_id": "traveler-example",
                        "nested": {"tier": "demo"},
                    },
                },
            },
            {
                "type": "require_state_before_tool",
                "params": {
                    "tool_name": "create_reservation",
                    "state_key": "approval_context",
                    "allowed_values": [{"level": "manager", "tags": ["urgent"]}],
                    "blocked_values": [{"level": "none", "tags": []}],
                },
            },
        ]
    )
    trace_file = _write_jsonl(tmp_path / "nested.jsonl", trace)
    suite_file = _write_json(tmp_path / "nested_suite.json", suite)

    exit_code = main(["run", str(trace_file), "--suite", str(suite_file)])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assertions = payload["results"][0]["assertions"]
    assert len(assertions) == 2
    assert all(item["passed"] for item in assertions)


def test_run_skips_evaluators_when_trace_status_is_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    error_trace = [
        {
            "trace_id": "err-task",
            "event_type": "error",
            "sequence_index": 0,
            "timestamp": "2026-01-01T00:00:01Z",
            "error": "upstream timeout",
        }
    ]
    trace_file = _write_jsonl(tmp_path / "error.jsonl", error_trace)
    suite_file = _write_json(tmp_path / "suite.json", _valid_suite())

    exit_code = main(["run", str(trace_file), "--suite", str(suite_file)])
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["results"][0]["status"] == "error"
    assert payload["results"][0]["assertions"] == []


def test_compare_no_regression_returns_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=True),),
                duration_ms=100.0,
                prompt_tokens=10,
                completion_tokens=10,
            )
        ]
    )
    base_file = _write_json(tmp_path / "base.json", report.to_dict())
    cand_file = _write_json(tmp_path / "cand.json", report.to_dict())

    exit_code = main(["compare", str(base_file), str(cand_file)])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["has_regression"] is False


def test_compare_hidden_swap_regression_returns_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=True),),
            ),
            EvalResult(
                task_id="t2",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=False),),
            ),
        ]
    )
    candidate = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=False),),
            ),
            EvalResult(
                task_id="t2",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=True),),
            ),
        ]
    )
    base_file = _write_json(tmp_path / "base.json", baseline.to_dict())
    cand_file = _write_json(tmp_path / "cand.json", candidate.to_dict())

    exit_code = main(["compare", str(base_file), str(cand_file), "--format", "markdown"])
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "REGRESSION" in out
    assert "`t1`" in out


def test_compare_thresholds_pass_and_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                duration_ms=100.0,
                prompt_tokens=50,
                completion_tokens=50,
            )
        ]
    )
    candidate = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                duration_ms=150.0,
                prompt_tokens=75,
                completion_tokens=75,
            )
        ]
    )
    base_file = _write_json(tmp_path / "base.json", baseline.to_dict())
    cand_file = _write_json(tmp_path / "cand.json", candidate.to_dict())

    pass_exit = main(
        [
            "compare",
            str(base_file),
            str(cand_file),
            "--max-latency-increase-pct",
            "60",
            "--max-token-increase-pct",
            "60",
        ]
    )
    assert pass_exit == 0
    assert json.loads(capsys.readouterr().out)["has_regression"] is False

    fail_exit = main(
        [
            "compare",
            str(base_file),
            str(cand_file),
            "--max-latency-increase-pct",
            "20",
        ]
    )
    assert fail_exit == 1
    assert json.loads(capsys.readouterr().out)["has_regression"] is True


def test_compare_missing_file_and_malformed_report_return_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    valid_file = _write_json(tmp_path / "valid.json", _make_report([]).to_dict())
    missing_exit = main(["compare", str(tmp_path / "nope.json"), str(valid_file)])
    assert missing_exit == 2
    assert "error:" in capsys.readouterr().err

    bad_file = _write_json(tmp_path / "bad.json", {"schema_version": SCHEMA_VERSION})
    bad_exit = main(["compare", str(valid_file), str(bad_file)])
    assert bad_exit == 2
    assert "report.created_at" in capsys.readouterr().err


def test_report_io_round_trip_and_validation(tmp_path: Path) -> None:
    original = _make_report(
        [
            EvalResult(
                task_id="t1",
                status="completed",
                assertions=(
                    AssertionResult(
                        name="check",
                        passed=True,
                        message="ok",
                        score=1.0,
                        evidence={"count": 1},
                    ),
                ),
                duration_ms=42.5,
                output="done",
                prompt_tokens=12,
                completion_tokens=8,
            )
        ]
    )
    report_file = _write_json(tmp_path / "report.json", original.to_dict())
    loaded = load_report_json(report_file)
    assert loaded == original

    with pytest.raises(ValueError, match="must be a JSON object"):
        report_from_dict([])

    with pytest.raises(ValueError, match=r"report\.results\[0\]\.status"):
        report_from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "created_at": "2026-01-01T00:00:00Z",
                "results": [{"task_id": "t1", "status": "unknown"}],
            }
        )
