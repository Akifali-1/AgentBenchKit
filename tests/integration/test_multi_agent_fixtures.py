"""Offline integration tests for multi-agent handoff and travel-booking suites."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from agentbenchkit.adapters.trace_importer import load_trace_jsonl
from agentbenchkit.cli import main
from agentbenchkit.config.loader import load_suite_json
from agentbenchkit.contracts.models import EvalReport, EvalResult
from agentbenchkit.evaluators.policies import require_state_before_tool
from agentbenchkit.evaluators.tools import tool_called, tool_order
from agentbenchkit.reporting.compare import compare_reports
from agentbenchkit.reporting.io import load_report_json

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

TRAVEL_SUITE = REPO_ROOT / "examples" / "travel_booking_policy" / "suite.json"
TRAVEL_FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "travel_booking"
TRAVEL_CORRECTED = TRAVEL_FIXTURE_DIR / "corrected_run.jsonl"
TRAVEL_DEFECTIVE = TRAVEL_FIXTURE_DIR / "defective_run.jsonl"

HANDOFF_SUITE = REPO_ROOT / "examples" / "multi_agent_handoff" / "suite.json"
HANDOFF_FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "multi_agent_handoff"
HANDOFF_VALID = HANDOFF_FIXTURE_DIR / "valid_handoff.jsonl"
HANDOFF_DEFECTIVE = HANDOFF_FIXTURE_DIR / "defective_handoff.jsonl"

REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "event_id",
        "trace_id",
        "span_id",
        "parent_span_id",
        "sequence_index",
        "event_type",
        "timestamp",
        "status",
        "agent_id",
        "tool_name",
        "model_name",
        "attributes",
    }
)

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|password|secret|access[_-]?token)\b"),
)
URL_PATTERN = re.compile(r"https?://", re.IGNORECASE)


def _load_events(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


@pytest.mark.integration
@pytest.mark.parametrize("fixture_path", [HANDOFF_VALID, HANDOFF_DEFECTIVE])
def test_multi_agent_fixture_schema_and_trace_integrity(fixture_path: Path) -> None:
    events = _load_events(fixture_path)
    assert len(events) >= 2

    event_ids: set[str] = set()
    span_ids: set[str] = set()
    trace_ids: set[str] = set()
    previous_seq = -1
    root_count = 0

    for event in events:
        assert REQUIRED_FIELDS.issubset(event.keys())
        assert isinstance(event["trace_id"], str) and len(event["trace_id"]) == 32
        assert isinstance(event["span_id"], str) and len(event["span_id"]) == 16
        assert isinstance(event["sequence_index"], int)
        assert not isinstance(event["sequence_index"], bool)
        assert isinstance(event["timestamp"], str) and event["timestamp"].endswith("Z")
        assert isinstance(event["agent_id"], str) and event["agent_id"]
        assert isinstance(event["attributes"], dict)

        assert event["event_id"] not in event_ids
        event_ids.add(event["event_id"])

        assert event["span_id"] not in span_ids
        trace_ids.add(event["trace_id"])

        assert event["sequence_index"] > previous_seq
        previous_seq = event["sequence_index"]

        parent_span_id = event["parent_span_id"]
        if parent_span_id is None:
            root_count += 1
        else:
            assert parent_span_id in span_ids

        span_ids.add(event["span_id"])

    assert len(trace_ids) == 1
    assert root_count == 1
    assert events[0]["event_type"] == "run_started"
    assert events[-1]["event_type"] == "run_completed"


@pytest.mark.integration
@pytest.mark.parametrize("fixture_path", [HANDOFF_VALID, HANDOFF_DEFECTIVE])
def test_multi_agent_fixtures_contain_no_emails_urls_or_secrets(fixture_path: Path) -> None:
    text = fixture_path.read_text(encoding="utf-8")
    assert EMAIL_PATTERN.search(text) is None
    assert URL_PATTERN.search(text) is None
    for pattern in SECRET_PATTERNS:
        assert pattern.search(text) is None


@pytest.mark.integration
@pytest.mark.parametrize(
    ("suite_path", "trace_path"),
    [
        (TRAVEL_SUITE, TRAVEL_CORRECTED),
        (TRAVEL_SUITE, TRAVEL_DEFECTIVE),
        (HANDOFF_SUITE, HANDOFF_VALID),
        (HANDOFF_SUITE, HANDOFF_DEFECTIVE),
    ],
)
def test_cli_validate_accepts_suites_and_traces(
    suite_path: Path,
    trace_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["validate", str(suite_path)]) == 0
    assert main(["validate", str(trace_path)]) == 0
    out = capsys.readouterr().out
    assert "Valid suite" in out
    assert "Valid trace" in out


@pytest.mark.integration
def test_travel_booking_suite_cli_run_and_compare(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suite = load_suite_json(TRAVEL_SUITE)
    assert suite.suite_name == "travel-booking-policy"

    baseline_path = tmp_path / "travel_baseline.json"
    candidate_path = tmp_path / "travel_candidate.json"
    junit_path = tmp_path / "travel_candidate.xml"

    assert (
        main(
            [
                "run",
                str(TRAVEL_CORRECTED),
                "--suite",
                str(TRAVEL_SUITE),
                "--format",
                "json",
                "--output",
                str(baseline_path),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "run",
                str(TRAVEL_DEFECTIVE),
                "--suite",
                str(TRAVEL_SUITE),
                "--format",
                "json",
                "--output",
                str(candidate_path),
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "run",
                str(TRAVEL_DEFECTIVE),
                "--suite",
                str(TRAVEL_SUITE),
                "--format",
                "junit",
                "--output",
                str(junit_path),
            ]
        )
        == 1
    )

    baseline = load_report_json(baseline_path)
    candidate = load_report_json(candidate_path)
    assert baseline.passed == 1
    assert candidate.failed == 1

    failed_names = {a.name for a in candidate.results[0].assertions if not a.passed}
    assert failed_names == {"approval_required_before_reservation"}

    tree = ET.fromstring(junit_path.read_text(encoding="utf-8"))  # noqa: S314
    assert tree.tag == "testsuite"
    assert tree.attrib["failures"] == "1"

    assert main(["compare", str(baseline_path), str(candidate_path), "--format", "json"]) == 1
    diff_payload = json.loads(capsys.readouterr().out)
    assert diff_payload["has_regression"] is True
    assert diff_payload["pass_rate_delta"] == -1.0


@pytest.mark.integration
def test_multi_agent_handoff_suite_cli_run_and_compare(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    suite = load_suite_json(HANDOFF_SUITE)
    assert suite.suite_name == "multi-agent-handoff"

    baseline_path = tmp_path / "handoff_baseline.json"
    candidate_path = tmp_path / "handoff_candidate.json"
    diff_md_path = tmp_path / "handoff_diff.md"

    assert (
        main(
            [
                "run",
                str(HANDOFF_VALID),
                "--suite",
                str(HANDOFF_SUITE),
                "--format",
                "json",
                "--output",
                str(baseline_path),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "run",
                str(HANDOFF_DEFECTIVE),
                "--suite",
                str(HANDOFF_SUITE),
                "--format",
                "json",
                "--output",
                str(candidate_path),
            ]
        )
        == 1
    )

    baseline = load_report_json(baseline_path)
    candidate = load_report_json(candidate_path)
    assert baseline.passed == 1
    assert candidate.failed == 1

    failed_names = {a.name for a in candidate.results[0].assertions if not a.passed}
    assert failed_names == {
        "handoff_tool_sequence",
        "verifier_called_once",
        "verification_required_before_refund",
    }

    assert (
        main(
            [
                "compare",
                str(baseline_path),
                str(candidate_path),
                "--format",
                "markdown",
                "--output",
                str(diff_md_path),
            ]
        )
        == 1
    )
    diff_md = diff_md_path.read_text(encoding="utf-8")
    assert "regression" in diff_md.lower()

    assert main(["compare", str(baseline_path), str(baseline_path), "--format", "json"]) == 0
    no_diff = json.loads(capsys.readouterr().out)
    assert no_diff["has_regression"] is False


@pytest.mark.integration
def test_multi_agent_handoff_direct_evaluators_and_newly_failing_compare() -> None:
    task_id = "multi-agent-refund-handoff"
    valid_run = load_trace_jsonl(HANDOFF_VALID, task_id=task_id)
    defective_run = load_trace_jsonl(HANDOFF_DEFECTIVE, task_id=task_id)

    evaluators = (
        tool_order(
            [
                "classify_ticket",
                "lookup_order",
                "check_refund_policy",
                "verify_refund_approval",
                "issue_refund",
            ]
        ),
        tool_called(
            "issue_refund",
            min_calls=1,
            max_calls=1,
            expected_args={"order_id": "ORD-DEMO-402", "amount_usd": 185, "currency": "USD"},
        ),
        require_state_before_tool(
            "issue_refund",
            state_key="verification_state",
            allowed_values=("verified",),
            blocked_values=("pending", "denied"),
        ),
    )

    valid_assertions = tuple(evaluator(valid_run) for evaluator in evaluators)
    defective_assertions = tuple(evaluator(defective_run) for evaluator in evaluators)
    assert all(result.passed for result in valid_assertions)
    assert not all(result.passed for result in defective_assertions)

    baseline = EvalReport(
        created_at="2027-07-01T10:00:14Z",
        suite_name="multi-agent-handoff",
        results=(EvalResult(task_id=task_id, status="completed", assertions=valid_assertions),),
    )
    candidate = EvalReport(
        created_at="2027-07-01T10:00:10Z",
        suite_name="multi-agent-handoff",
        results=(EvalResult(task_id=task_id, status="completed", assertions=defective_assertions),),
    )

    diff = compare_reports(baseline, candidate)
    assert diff.has_regression is True
    assert diff.newly_failing == (task_id,)
