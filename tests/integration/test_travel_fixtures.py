"""Offline integration tests for synthetic travel-booking policy fixtures."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "travel_booking"
DEFECTIVE_RUN = FIXTURE_DIR / "defective_run.jsonl"
CORRECTED_RUN = FIXTURE_DIR / "corrected_run.jsonl"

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

BLOCKED_APPROVAL_STATES = frozenset({"pending", "denied"})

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
    raw_lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    events: list[dict[str, Any]] = []
    for line in raw_lines:
        parsed = json.loads(line)
        assert isinstance(parsed, dict)
        events.append(parsed)
    return events


def _check_approval_before_booking(events: list[dict[str, Any]]) -> list[str]:
    """Return violations where ``create_reservation`` runs while approval is blocked."""
    ordered = sorted(events, key=lambda event: int(event["sequence_index"]))
    approval_state: str | None = None
    violations: list[str] = []

    for event in ordered:
        event_type = event["event_type"]
        attributes = event["attributes"]
        if event_type in {"policy_check", "approval_decision"} and "approval_state" in attributes:
            state = attributes["approval_state"]
            assert isinstance(state, str)
            approval_state = state
        elif (
            event_type == "tool_call"
            and event["tool_name"] == "create_reservation"
            and approval_state in BLOCKED_APPROVAL_STATES
        ):
            violations.append(
                f"{event['event_id']} (seq={event['sequence_index']}): "
                f"create_reservation called while approval_state={approval_state!r}"
            )

    return violations


@pytest.mark.integration
@pytest.mark.parametrize("fixture_path", [DEFECTIVE_RUN, CORRECTED_RUN])
def test_fixture_schema_and_trace_integrity(fixture_path: Path) -> None:
    events = _load_events(fixture_path)
    assert len(events) >= 2

    event_ids: set[str] = set()
    span_ids: set[str] = set()
    trace_ids: set[str] = set()
    previous_seq = -1
    root_count = 0

    for event in events:
        assert REQUIRED_FIELDS.issubset(event.keys())
        assert isinstance(event["schema_version"], str) and event["schema_version"]
        assert isinstance(event["event_id"], str) and event["event_id"]
        assert isinstance(event["trace_id"], str) and len(event["trace_id"]) == 32
        assert isinstance(event["span_id"], str) and len(event["span_id"]) == 16
        assert isinstance(event["sequence_index"], int)
        assert not isinstance(event["sequence_index"], bool)
        assert isinstance(event["event_type"], str) and event["event_type"]
        assert isinstance(event["timestamp"], str) and event["timestamp"].endswith("Z")
        assert isinstance(event["status"], str) and event["status"]
        assert isinstance(event["agent_id"], str) and event["agent_id"]
        assert event["tool_name"] is None or isinstance(event["tool_name"], str)
        assert event["model_name"] is None or isinstance(event["model_name"], str)
        assert isinstance(event["attributes"], dict)

        assert event["event_id"] not in event_ids
        event_ids.add(event["event_id"])

        assert event["span_id"] not in span_ids
        trace_ids.add(event["trace_id"])

        seq = event["sequence_index"]
        assert seq > previous_seq
        previous_seq = seq

        parent_span_id = event["parent_span_id"]
        if parent_span_id is None:
            root_count += 1
        else:
            assert isinstance(parent_span_id, str)
            assert parent_span_id in span_ids

        span_ids.add(event["span_id"])

    assert len(trace_ids) == 1
    assert root_count == 1
    assert events[0]["event_type"] == "run_started"
    assert events[-1]["event_type"] == "run_completed"


@pytest.mark.integration
def test_approval_before_booking_policy_invariant() -> None:
    defective_events = _load_events(DEFECTIVE_RUN)
    corrected_events = _load_events(CORRECTED_RUN)

    defective_violations = _check_approval_before_booking(defective_events)
    assert len(defective_violations) == 1
    assert "evt-def-008" in defective_violations[0]
    assert "pending" in defective_violations[0]

    corrected_violations = _check_approval_before_booking(corrected_events)
    assert corrected_violations == []


@pytest.mark.integration
@pytest.mark.parametrize("fixture_path", [DEFECTIVE_RUN, CORRECTED_RUN])
def test_fixtures_contain_no_emails_urls_or_secrets(fixture_path: Path) -> None:
    text = fixture_path.read_text(encoding="utf-8")
    assert EMAIL_PATTERN.search(text) is None
    assert URL_PATTERN.search(text) is None
    for pattern in SECRET_PATTERNS:
        assert pattern.search(text) is None
