"""Unit tests for the JSONL and OpenTelemetry-shaped trace importer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentbenchkit.adapters import (
    TraceImportError,
    event_from_mapping,
    load_trace_jsonl,
    load_trace_records,
)
from agentbenchkit.adapters import trace_importer as trace_importer_module
from agentbenchkit.contracts import ToolCall


def _write_jsonl(path: Path, lines: list[str | dict[str, Any]]) -> Path:
    content = "\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines)
    path.write_text(content + "\n", encoding="utf-8")
    return path


def test_public_exports_match_module() -> None:
    assert trace_importer_module.TraceImportError is TraceImportError
    assert trace_importer_module.event_from_mapping is event_from_mapping
    assert trace_importer_module.load_trace_jsonl is load_trace_jsonl
    assert trace_importer_module.load_trace_records is load_trace_records


def test_event_from_mapping_spantrace_style_and_unknown_attributes() -> None:
    event = event_from_mapping(
        {
            "event_type": "tool_call",
            "sequence_index": 2,
            "timestamp": "2026-01-15T10:00:02Z",
            "trace_id": "trace-abc",
            "span_id": "span-2",
            "parent_span_id": "span-1",
            "agent_id": "planner",
            "model_name": "gpt-4o-mini",
            "tool_name": "search_docs",
            "tool_arguments": {"query": "contracts"},
            "tool_result": {"hits": 3},
            "duration_ms": 45.5,
            "call_index": 0,
            "status": "ok",
            "attributes": {"env": "ci"},
            "custom_tag": "alpha",
            "schema_version": "1.0",
        }
    )

    assert event.event_type == "tool_call"
    assert event.sequence_index == 2
    assert event.timestamp == "2026-01-15T10:00:02Z"
    assert event.agent_id == "planner"
    assert event.span_id == "span-2"
    assert event.parent_span_id == "span-1"
    assert event.model_name == "gpt-4o-mini"
    assert event.tool_call == ToolCall(
        name="search_docs",
        arguments={"query": "contracts"},
        result={"hits": 3},
        error=None,
        duration_ms=45.5,
        call_index=0,
    )
    assert event.attributes["env"] == "ci"
    assert event.attributes["status"] == "ok"
    assert event.attributes["custom_tag"] == "alpha"
    assert event.attributes["trace_id"] == "trace-abc"
    assert event.attributes["schema_version"] == "1.0"


def test_event_from_mapping_tool_name_rules_and_aliases() -> None:
    # Non-tool_call event without explicit arguments keeps tool_name in attributes only.
    info_event = event_from_mapping(
        {
            "event_type": "span_note",
            "tool_name": "calculator",
            "result": 42,
        },
        default_sequence_index=3,
    )
    assert info_event.sequence_index == 3
    assert info_event.tool_call is None
    assert info_event.attributes["tool_name"] == "calculator"
    assert info_event.attributes["result"] == 42

    # Non-tool_call event with explicit arguments populates ToolCall.
    with_args = event_from_mapping(
        {
            "event_type": "tool_end",
            "tool_name": "calculator",
            "arguments": {"expr": "2 + 2"},
            "result": 4,
        }
    )
    assert with_args.tool_call == ToolCall(
        name="calculator",
        arguments={"expr": "2 + 2"},
        result=4,
    )

    # Nested tool_call mapping is also supported.
    nested = event_from_mapping(
        {
            "event_type": "span",
            "tool_call": {
                "name": "lookup",
                "arguments": {"id": "item-1"},
                "result": {"found": True},
                "duration_ms": 12.0,
            },
        }
    )
    assert nested.tool_call == ToolCall(
        name="lookup",
        arguments={"id": "item-1"},
        result={"found": True},
        duration_ms=12.0,
    )


def test_event_from_mapping_missing_event_type_and_bad_types() -> None:
    with pytest.raises(TraceImportError, match="event_type"):
        event_from_mapping({"sequence_index": 0})

    with pytest.raises(TraceImportError, match="event_type"):
        event_from_mapping({"event_type": "   "})

    with pytest.raises(TraceImportError, match="sequence_index"):
        event_from_mapping({"event_type": "llm_call", "sequence_index": True})

    with pytest.raises(TraceImportError, match="sequence_index"):
        event_from_mapping({"event_type": "llm_call", "sequence_index": -1})

    with pytest.raises(TraceImportError, match="tool_arguments"):
        event_from_mapping(
            {
                "event_type": "tool_call",
                "tool_name": "fetch",
                "tool_arguments": ["not", "a", "mapping"],
            }
        )

    with pytest.raises(TraceImportError, match="duration_ms"):
        event_from_mapping({"event_type": "span", "duration_ms": float("nan")})

    with pytest.raises(TraceImportError, match="attributes"):
        event_from_mapping({"event_type": "span", "attributes": "bad"})


def test_load_trace_jsonl_multi_span_deterministic_sorting_and_metadata(tmp_path: Path) -> None:
    trace_file = _write_jsonl(
        tmp_path / "sample_trace.jsonl",
        [
            "",
            {
                "event_type": "tool_call",
                "sequence_index": 2,
                "timestamp": "2026-01-15T10:00:03Z",
                "trace_id": "trace-001",
                "schema_version": "1.0",
                "span_id": "span-3",
                "parent_span_id": "span-1",
                "tool_name": "read_file",
                "arguments": {"path": "README.md"},
                "result": "ok",
            },
            "   ",
            {
                "event_type": "llm_call",
                "sequence_index": 1,
                "timestamp": "2026-01-15T10:00:01Z",
                "trace_id": "trace-001",
                "span_id": "span-1",
                "model_name": "claude-sonnet",
            },
            {
                "event_type": "tool_call",
                "sequence_index": 2,
                "timestamp": "2026-01-15T10:00:02Z",
                "trace_id": "trace-001",
                "span_id": "span-2",
                "parent_span_id": "span-1",
                "tool_name": "list_dir",
                "tool_arguments": {"path": "src"},
            },
            {
                "event_type": "tool_call",
                "sequence_index": 2,
                "timestamp": "2026-01-15T10:00:02Z",
                "trace_id": "trace-001",
                "span_id": "span-2b",
                "parent_span_id": "span-1",
                "tool_name": "stat_file",
                "tool_arguments": {"path": "pyproject.toml"},
            },
        ],
    )

    run = load_trace_jsonl(trace_file)

    assert run.task_id == "trace-001"
    assert run.status == "completed"
    assert run.error is None
    assert dict(run.metadata) == {"trace_id": "trace-001", "schema_version": "1.0"}
    assert [event.span_id for event in run.trajectory] == [
        "span-1",
        "span-2",
        "span-2b",
        "span-3",
    ]
    assert [tc.name for tc in run.tool_calls] == ["list_dir", "stat_file", "read_file"]


def test_load_trace_jsonl_task_id_precedence_and_optional_fields(tmp_path: Path) -> None:
    no_trace_id_file = _write_jsonl(
        tmp_path / "fallback_stem.jsonl",
        [{"event_type": "agent_start"}],
    )

    derived = load_trace_jsonl(no_trace_id_file)
    assert derived.task_id == "fallback_stem"
    assert derived.status == "completed"
    assert derived.tool_calls == ()
    assert len(derived.trajectory) == 1
    assert derived.trajectory[0].sequence_index == 0
    assert derived.trajectory[0].timestamp is None
    assert dict(derived.metadata) == {}

    explicit = load_trace_jsonl(no_trace_id_file, task_id="explicit-task")
    assert explicit.task_id == "explicit-task"


def test_load_trace_records_error_status_propagation() -> None:
    status_err_run = load_trace_records(
        [
            {"event_type": "span_start", "sequence_index": 0},
            {"event_type": "llm_call", "sequence_index": 1, "status": "ERROR"},
        ],
        task_id="task-status-err",
    )
    assert status_err_run.status == "error"
    assert status_err_run.error is None

    exception_event_run = load_trace_records(
        [
            {"event_type": "exception", "sequence_index": 0, "error": "rate limit exceeded"},
        ],
        task_id="task-exc-err",
    )
    assert exception_event_run.status == "error"
    assert exception_event_run.error == "rate limit exceeded"

    tool_err_run = load_trace_records(
        [
            {
                "event_type": "tool_call",
                "sequence_index": 0,
                "tool_name": "fetch_url",
                "tool_arguments": {"url": "https://example.invalid"},
                "error": "connection refused",
            }
        ],
        task_id="task-tool-err",
    )
    assert tool_err_run.status == "error"
    assert tool_err_run.error == "connection refused"
    assert tool_err_run.tool_calls[0].error == "connection refused"


def test_load_trace_jsonl_error_line_numbers_and_empty_file(tmp_path: Path) -> None:
    bad_json = _write_jsonl(
        tmp_path / "bad_json.jsonl",
        [
            {"event_type": "start"},
            "",
            "{not valid json",
        ],
    )
    with pytest.raises(TraceImportError, match="Line 3") as exc_info:
        load_trace_jsonl(bad_json)
    assert exc_info.value.line_number == 3

    non_object = _write_jsonl(
        tmp_path / "non_object.jsonl",
        [
            {"event_type": "start"},
            "[1, 2, 3]",
        ],
    )
    with pytest.raises(TraceImportError, match="Line 2") as exc_info:
        load_trace_jsonl(non_object)
    assert exc_info.value.line_number == 2

    missing_event_type = _write_jsonl(
        tmp_path / "missing_event_type.jsonl",
        [
            {"event_type": "start"},
            {"sequence_index": 1, "tool_name": "noop"},
        ],
    )
    with pytest.raises(TraceImportError, match="Line 2") as exc_info:
        load_trace_jsonl(missing_event_type)
    assert exc_info.value.line_number == 2

    empty_file = tmp_path / "empty.jsonl"
    empty_file.write_text("\n   \n", encoding="utf-8")
    with pytest.raises(TraceImportError, match="no records"):
        load_trace_jsonl(empty_file)


def test_load_trace_records_rejects_empty_and_non_mapping() -> None:
    with pytest.raises(TraceImportError, match="no records"):
        load_trace_records([], task_id="empty")

    with pytest.raises(TraceImportError, match="mapping"):
        load_trace_records(["not-a-mapping"], task_id="bad")  # type: ignore[list-item]
