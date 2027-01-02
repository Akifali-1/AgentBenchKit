"""Generic JSONL and OpenTelemetry-shaped trace importer."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from agentbenchkit.contracts.models import AgentRun, RunStatus, ToolCall, TrajectoryEvent

__all__ = [
    "TraceImportError",
    "event_from_mapping",
    "load_trace_jsonl",
    "load_trace_records",
]

_ERROR_EVENT_TYPES: Final[frozenset[str]] = frozenset({"error", "exception"})
_ERROR_STATUS_VALUES: Final[frozenset[str]] = frozenset({"error", "exception"})
_MISSING: Final[object] = object()

_RESERVED_EVENT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "event_type",
        "sequence_index",
        "timestamp",
        "agent_id",
        "span_id",
        "parent_span_id",
        "model_name",
        "tool_call",
        "tool_name",
        "tool_arguments",
        "arguments",
        "tool_result",
        "result",
        "error",
        "duration_ms",
        "call_index",
        "attributes",
        "status",
    }
)


class TraceImportError(ValueError):
    """Raised when a trace record or JSONL file cannot be imported."""

    def __init__(self, message: str, *, line_number: int | None = None) -> None:
        self.line_number = line_number
        formatted = f"Line {line_number}: {message}" if line_number is not None else message
        super().__init__(formatted)


def _require_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TraceImportError(f"{field_name} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise TraceImportError(f"{field_name} must be a non-empty string")
    return value


def _optional_non_empty_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_non_empty_str(value, field_name)


def _optional_str(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TraceImportError(f"{field_name} must be a string, got {type(value).__name__}")
    return value


def _require_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TraceImportError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise TraceImportError(f"{field_name} must be non-negative, got {value}")
    return value


def _optional_non_negative_int(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    return _require_non_negative_int(value, field_name)


def _optional_non_negative_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TraceImportError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise TraceImportError(f"{field_name} must be finite, got {value!r}")
    if result < 0.0:
        raise TraceImportError(f"{field_name} must be non-negative, got {value}")
    return result + 0.0


def _copy_str_mapping(value: object, field_name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TraceImportError(f"{field_name} must be a mapping, got {type(value).__name__}")
    copied: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise TraceImportError(f"{field_name} keys must be strings, got {type(key).__name__}")
        copied[key] = item
    return copied


def _extract_tool_arguments(
    record: Mapping[str, Any],
    *,
    field_prefix: str = "",
) -> dict[str, Any]:
    if "tool_arguments" in record and record["tool_arguments"] is not None:
        return _copy_str_mapping(record["tool_arguments"], f"{field_prefix}tool_arguments")
    if "arguments" in record and record["arguments"] is not None:
        return _copy_str_mapping(record["arguments"], f"{field_prefix}arguments")
    return {}


def _extract_tool_result_or_missing(record: Mapping[str, Any]) -> Any:
    if "tool_result" in record:
        return record["tool_result"]
    if "result" in record:
        return record["result"]
    return _MISSING


def _extract_tool_result(record: Mapping[str, Any]) -> Any:
    result = _extract_tool_result_or_missing(record)
    return None if result is _MISSING else result


def _build_tool_call(
    record: Mapping[str, Any],
    *,
    event_type: str,
    error: str | None,
    duration_ms: float | None,
    call_index: int | None,
) -> ToolCall | None:
    raw_tool_call = record.get("tool_call")
    if raw_tool_call is not None:
        if isinstance(raw_tool_call, ToolCall):
            return raw_tool_call
        tc_map = _copy_str_mapping(raw_tool_call, "tool_call")
        name_value = tc_map.get("name")
        if name_value is None:
            name_value = tc_map.get("tool_name")
        if name_value is None:
            name_value = record.get("tool_name")
        name = _require_non_empty_str(name_value, "tool_call.name")
        arguments = _extract_tool_arguments(tc_map, field_prefix="tool_call.")
        if not arguments and (
            ("tool_arguments" in record and record["tool_arguments"] is not None)
            or ("arguments" in record and record["arguments"] is not None)
        ):
            arguments = _extract_tool_arguments(record)
        result = _extract_tool_result_or_missing(tc_map)
        if result is _MISSING:
            result = _extract_tool_result(record)
        tc_error = _optional_str(tc_map.get("error"), "tool_call.error")
        if tc_error is None:
            tc_error = error
        tc_duration = _optional_non_negative_float(
            tc_map.get("duration_ms"), "tool_call.duration_ms"
        )
        if tc_duration is None:
            tc_duration = duration_ms
        tc_call_index = _optional_non_negative_int(tc_map.get("call_index"), "tool_call.call_index")
        if tc_call_index is None:
            tc_call_index = call_index
        return ToolCall(
            name=name,
            arguments=arguments,
            result=result,
            error=tc_error,
            duration_ms=tc_duration,
            call_index=tc_call_index,
        )

    tool_name = _optional_non_empty_str(record.get("tool_name"), "tool_name")
    has_explicit_args = ("tool_arguments" in record and record["tool_arguments"] is not None) or (
        "arguments" in record and record["arguments"] is not None
    )
    if tool_name is not None and (event_type == "tool_call" or has_explicit_args):
        arguments = _extract_tool_arguments(record)
        result = _extract_tool_result(record)
        return ToolCall(
            name=tool_name,
            arguments=arguments,
            result=result,
            error=error,
            duration_ms=duration_ms,
            call_index=call_index,
        )

    return None


def event_from_mapping(
    record: Mapping[str, Any],
    *,
    default_sequence_index: int = 0,
) -> TrajectoryEvent:
    """Convert a normalized trace record mapping into a ``TrajectoryEvent``."""
    if not isinstance(record, Mapping):
        raise TraceImportError(f"Trace record must be a mapping, got {type(record).__name__}")
    for key in record:
        if not isinstance(key, str):
            raise TraceImportError(f"Trace record keys must be strings, got {type(key).__name__}")

    default_seq = _require_non_negative_int(default_sequence_index, "default_sequence_index")
    event_type = _require_non_empty_str(record.get("event_type"), "event_type")

    raw_seq = record.get("sequence_index")
    sequence_index = (
        default_seq if raw_seq is None else _require_non_negative_int(raw_seq, "sequence_index")
    )

    timestamp = _optional_non_empty_str(record.get("timestamp"), "timestamp")
    agent_id = _optional_non_empty_str(record.get("agent_id"), "agent_id")
    span_id = _optional_non_empty_str(record.get("span_id"), "span_id")
    parent_span_id = _optional_non_empty_str(record.get("parent_span_id"), "parent_span_id")
    model_name = _optional_non_empty_str(record.get("model_name"), "model_name")
    error = _optional_str(record.get("error"), "error")
    duration_ms = _optional_non_negative_float(record.get("duration_ms"), "duration_ms")
    call_index = _optional_non_negative_int(record.get("call_index"), "call_index")
    status = _optional_non_empty_str(record.get("status"), "status")

    raw_attrs = record.get("attributes")
    attributes = {} if raw_attrs is None else _copy_str_mapping(raw_attrs, "attributes")

    tool_call = _build_tool_call(
        record,
        event_type=event_type,
        error=error,
        duration_ms=duration_ms,
        call_index=call_index,
    )

    has_non_empty_error = error is not None and bool(error.strip())
    has_tc_error = (
        tool_call is not None and tool_call.error is not None and bool(tool_call.error.strip())
    )
    raw_attr_error = attributes.get("error")
    has_attr_error = isinstance(raw_attr_error, str) and bool(raw_attr_error.strip())

    if status is not None:
        attributes["status"] = status
    if tool_call is None:
        if record.get("tool_name") is not None:
            tool_name = _require_non_empty_str(record["tool_name"], "tool_name")
            attributes.setdefault("tool_name", tool_name)
        if "tool_arguments" in record and record["tool_arguments"] is not None:
            attributes.setdefault(
                "tool_arguments",
                _copy_str_mapping(record["tool_arguments"], "tool_arguments"),
            )
        elif "arguments" in record and record["arguments"] is not None:
            attributes.setdefault(
                "arguments",
                _copy_str_mapping(record["arguments"], "arguments"),
            )
        if "tool_result" in record:
            attributes.setdefault("tool_result", record["tool_result"])
        elif "result" in record:
            attributes.setdefault("result", record["result"])
        if error is not None and (has_non_empty_error or not has_attr_error):
            attributes["error"] = error
        if duration_ms is not None:
            attributes.setdefault("duration_ms", duration_ms)
        if call_index is not None:
            attributes.setdefault("call_index", call_index)
    elif has_non_empty_error and not has_tc_error:
        attributes["error"] = error

    for key, value in record.items():
        if key not in _RESERVED_EVENT_KEYS:
            attributes.setdefault(key, value)

    try:
        return TrajectoryEvent(
            event_type=event_type,
            sequence_index=sequence_index,
            timestamp=timestamp,
            agent_id=agent_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            tool_call=tool_call,
            model_name=model_name,
            attributes=attributes,
        )
    except (TypeError, ValueError) as exc:
        raise TraceImportError(str(exc)) from exc


def _extract_event_error(event: TrajectoryEvent) -> tuple[bool, str | None]:
    has_error = event.event_type.strip().lower() in _ERROR_EVENT_TYPES
    error_message: str | None = None

    raw_status = event.attributes.get("status")
    if isinstance(raw_status, str) and raw_status.strip().lower() in _ERROR_STATUS_VALUES:
        has_error = True

    if (
        event.tool_call is not None
        and event.tool_call.error is not None
        and event.tool_call.error.strip()
    ):
        has_error = True
        error_message = event.tool_call.error

    raw_error = event.attributes.get("error")
    if isinstance(raw_error, str) and raw_error.strip():
        has_error = True
        if error_message is None:
            error_message = raw_error

    return has_error, error_message


def _build_agent_run(
    indexed_records: Sequence[tuple[int, Mapping[str, Any]]],
    *,
    task_id: str | None,
    fallback_task_id: str | None,
    with_line_numbers: bool,
) -> AgentRun:
    if not indexed_records:
        raise TraceImportError("Trace contains no records")

    parsed_items: list[tuple[TrajectoryEvent, int, str | None, str | None]] = []
    for position, (line_no, record) in enumerate(indexed_records):
        try:
            trace_id = _optional_non_empty_str(record.get("trace_id"), "trace_id")
            schema_version = _optional_non_empty_str(
                record.get("schema_version"),
                "schema_version",
            )
            event = event_from_mapping(record, default_sequence_index=position)
        except TraceImportError as exc:
            if with_line_numbers:
                raise TraceImportError(str(exc), line_number=line_no) from exc
            raise
        parsed_items.append((event, line_no, trace_id, schema_version))

    parsed_items.sort(key=lambda item: (item[0].sequence_index, item[0].timestamp or "", item[1]))

    events = tuple(item[0] for item in parsed_items)
    trace_id_value = next((item[2] for item in parsed_items if item[2] is not None), None)
    schema_version_value = next((item[3] for item in parsed_items if item[3] is not None), None)

    if task_id is not None:
        resolved_task_id = _require_non_empty_str(task_id, "task_id")
    elif trace_id_value is not None:
        resolved_task_id = trace_id_value
    elif fallback_task_id is not None:
        resolved_task_id = _require_non_empty_str(fallback_task_id, "task_id")
    else:
        raise TraceImportError("task_id must be provided when trace records lack trace_id")

    tool_calls = tuple(event.tool_call for event in events if event.tool_call is not None)

    run_status: RunStatus = "completed"
    first_error: str | None = None
    for event in events:
        is_error, message = _extract_event_error(event)
        if is_error:
            run_status = "error"
            if first_error is None and message is not None:
                first_error = message

    metadata: dict[str, Any] = {}
    if trace_id_value is not None:
        metadata["trace_id"] = trace_id_value
    if schema_version_value is not None:
        metadata["schema_version"] = schema_version_value

    return AgentRun(
        task_id=resolved_task_id,
        status=run_status,
        tool_calls=tool_calls,
        trajectory=events,
        error=first_error,
        metadata=metadata,
    )


def _validate_records_sequence(records: object) -> Sequence[Any]:
    if isinstance(records, str | bytes) or not isinstance(records, Sequence):
        raise TraceImportError(
            f"records must be a sequence of mappings, got {type(records).__name__}"
        )
    return records


def load_trace_records(
    records: Sequence[Mapping[str, Any]],
    *,
    task_id: str,
) -> AgentRun:
    """Import an in-memory sequence of trace record mappings into an ``AgentRun``."""
    resolved_task_id = _require_non_empty_str(task_id, "task_id")
    validated_records = _validate_records_sequence(records)
    if not validated_records:
        raise TraceImportError("Trace contains no records")

    indexed_records: list[tuple[int, Mapping[str, Any]]] = []
    for index, record in enumerate(validated_records):
        if not isinstance(record, Mapping):
            raise TraceImportError(
                f"Record at index {index} must be a mapping, got {type(record).__name__}"
            )
        indexed_records.append((index, record))

    return _build_agent_run(
        indexed_records,
        task_id=resolved_task_id,
        fallback_task_id=None,
        with_line_numbers=False,
    )


def load_trace_jsonl(
    path: Path | str,
    *,
    task_id: str | None = None,
) -> AgentRun:
    """Import a UTF-8 JSONL trace file into an ``AgentRun``."""
    trace_path = Path(path)
    if task_id is not None:
        _require_non_empty_str(task_id, "task_id")

    indexed_records: list[tuple[int, Mapping[str, Any]]] = []
    with trace_path.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed: Any = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise TraceImportError(
                    f"Invalid JSON: {exc.msg}",
                    line_number=line_number,
                ) from exc
            except RecursionError as exc:
                raise TraceImportError(
                    "Invalid JSON: nesting depth exceeded recursion limit",
                    line_number=line_number,
                ) from exc
            if not isinstance(parsed, Mapping):
                raise TraceImportError(
                    f"Expected a JSON object, got {type(parsed).__name__}",
                    line_number=line_number,
                )
            indexed_records.append((line_number, parsed))

    if not indexed_records:
        raise TraceImportError(f"Trace file contains no records: {trace_path}")

    return _build_agent_run(
        indexed_records,
        task_id=task_id,
        fallback_task_id=trace_path.stem,
        with_line_numbers=True,
    )
