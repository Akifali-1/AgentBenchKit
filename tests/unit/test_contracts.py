"""Unit tests for AgentBenchKit core immutable contracts."""

from __future__ import annotations

import json
import math
from dataclasses import FrozenInstanceError
from types import MappingProxyType
from typing import Any

import pytest

from agentbenchkit.contracts import (
    SCHEMA_VERSION,
    AgentRun,
    AssertionResult,
    EvalReport,
    EvalResult,
    Task,
    ToolCall,
    TrajectoryEvent,
)


def test_schema_version_constant() -> None:
    assert SCHEMA_VERSION == "1.0"


def test_tool_call_valid_and_deep_immutability() -> None:
    raw_args: dict[str, Any] = {
        "query": "weather",
        "filters": {"cities": ["Paris", "London"]},
        "tags": {"fast", "cached"},
    }
    raw_result: dict[str, Any] = {"temperatures": [20, 18]}

    call = ToolCall(
        name="get_weather",
        arguments=raw_args,
        result=raw_result,
        error=None,
        duration_ms=12.5,
        call_index=0,
    )

    # Mutate caller-owned containers after construction.
    raw_args["query"] = "mutated"
    raw_args["filters"]["cities"].append("Berlin")
    raw_args["tags"].add("stale")
    raw_result["temperatures"].append(99)

    assert isinstance(call.arguments, MappingProxyType)
    assert isinstance(call.arguments["filters"], MappingProxyType)
    assert call.arguments["query"] == "weather"
    assert call.arguments["filters"]["cities"] == ("Paris", "London")
    assert call.arguments["tags"] == frozenset({"fast", "cached"})
    assert call.result == {"temperatures": [20, 18]}

    with pytest.raises(FrozenInstanceError):
        call.name = "other"  # type: ignore[misc]
    with pytest.raises(TypeError):
        call.arguments["extra"] = 1  # type: ignore[index]
    with pytest.raises(TypeError):
        call.arguments["filters"]["cities"] = ()  # type: ignore[index]

    assert call.to_dict() == {
        "name": "get_weather",
        "arguments": {
            "filters": {"cities": ["Paris", "London"]},
            "query": "weather",
            "tags": ["cached", "fast"],
        },
        "result": {"temperatures": [20, 18]},
        "error": None,
        "duration_ms": 12.5,
        "call_index": 0,
    }


def test_tool_call_normalizes_negative_zero_and_serializes_nested_structures() -> None:
    call = ToolCall(
        name="noop",
        arguments={},
        result=(1, {2: "non-str-key"}, frozenset({"b", "a"})),
        duration_ms=-0.0,
    )
    assert call.duration_ms == 0.0
    assert math.copysign(1.0, call.duration_ms) == 1.0
    assert call.to_dict()["result"] == [1, {2: "non-str-key"}, ["a", "b"]]


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"name": "", "arguments": {}}, ValueError),
        ({"name": "   ", "arguments": {}}, ValueError),
        ({"name": 123, "arguments": {}}, TypeError),
        ({"name": "t", "arguments": ["not-a-mapping"]}, TypeError),
        ({"name": "t", "arguments": {1: "bad-key"}}, TypeError),
        ({"name": "t", "arguments": {"nested": {1: "bad-key"}}}, TypeError),
        ({"name": "t", "arguments": {}, "error": 42}, TypeError),
        ({"name": "t", "arguments": {}, "duration_ms": -0.1}, ValueError),
        ({"name": "t", "arguments": {}, "duration_ms": math.nan}, ValueError),
        ({"name": "t", "arguments": {}, "duration_ms": math.inf}, ValueError),
        ({"name": "t", "arguments": {}, "duration_ms": True}, TypeError),
        ({"name": "t", "arguments": {}, "duration_ms": "1.0"}, TypeError),
        ({"name": "t", "arguments": {}, "call_index": -1}, ValueError),
        ({"name": "t", "arguments": {}, "call_index": False}, TypeError),
        ({"name": "t", "arguments": {}, "call_index": 1.5}, TypeError),
    ],
)
def test_tool_call_validation_errors(kwargs: dict[str, Any], exc_type: type[Exception]) -> None:
    with pytest.raises(exc_type):
        ToolCall(**kwargs)


def test_trajectory_event_valid_and_validation_errors() -> None:
    tool_call = ToolCall(name="search", arguments={"q": "abc"}, call_index=0)
    attrs: dict[str, Any] = {"step": 1, "nested": {"ok": True}}
    event = TrajectoryEvent(
        event_type="tool.call",
        sequence_index=0,
        timestamp="2026-01-01T00:00:00Z",
        agent_id="agent-1",
        span_id="span-1",
        parent_span_id="root",
        tool_call=tool_call,
        model_name="mock-model",
        attributes=attrs,
    )
    attrs["step"] = 99
    assert event.attributes["step"] == 1
    assert isinstance(event.attributes, MappingProxyType)
    assert event.to_dict()["tool_call"] == tool_call.to_dict()

    minimal = TrajectoryEvent(event_type="run.start", sequence_index=1)
    assert minimal.timestamp is None
    assert minimal.tool_call is None
    assert minimal.to_dict()["tool_call"] is None

    with pytest.raises(ValueError):
        TrajectoryEvent(event_type="", sequence_index=0)
    with pytest.raises(ValueError):
        TrajectoryEvent(event_type="run.start", sequence_index=-1)
    with pytest.raises(TypeError):
        TrajectoryEvent(event_type="run.start", sequence_index=True)
    with pytest.raises(ValueError):
        TrajectoryEvent(event_type="run.start", sequence_index=0, timestamp="  ")
    with pytest.raises(TypeError):
        TrajectoryEvent(event_type="run.start", sequence_index=0, tool_call="bad")  # type: ignore[arg-type]


def test_task_valid_coercion_and_validation_errors() -> None:
    metadata: dict[str, Any] = {"difficulty": "easy"}
    task = Task(
        task_id="task-1",
        prompt="Summarize the report.",
        metadata=metadata,
        tags=["smoke", "core"],  # type: ignore[arg-type]
        timeout_seconds=30,
    )
    metadata["difficulty"] = "hard"
    assert task.metadata["difficulty"] == "easy"
    assert task.tags == ("smoke", "core")
    assert task.timeout_seconds == 30.0
    assert isinstance(task.timeout_seconds, float)
    assert task.to_dict() == {
        "task_id": "task-1",
        "prompt": "Summarize the report.",
        "metadata": {"difficulty": "easy"},
        "tags": ["smoke", "core"],
        "timeout_seconds": 30.0,
    }

    minimal_task = Task(task_id="task-2", prompt="Say hi.")
    assert minimal_task.timeout_seconds is None
    assert minimal_task.tags == ()
    assert minimal_task.metadata == {}

    with pytest.raises(ValueError):
        Task(task_id="", prompt="hi")
    with pytest.raises(TypeError):
        Task(task_id="t1", prompt=123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Task(task_id="t1", prompt="hi", tags="smoke")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Task(task_id="t1", prompt="hi", tags=b"smoke")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Task(task_id="t1", prompt="hi", tags=("",))
    with pytest.raises(ValueError):
        Task(task_id="t1", prompt="hi", timeout_seconds=0)
    with pytest.raises(ValueError):
        Task(task_id="t1", prompt="hi", timeout_seconds=-5.0)
    with pytest.raises(ValueError):
        Task(task_id="t1", prompt="hi", timeout_seconds=math.inf)
    with pytest.raises(TypeError):
        Task(task_id="t1", prompt="hi", timeout_seconds=True)


def test_agent_run_total_tokens_and_validation() -> None:
    call = ToolCall(name="calc", arguments={"expr": "2+2"}, result=4)
    event = TrajectoryEvent(event_type="tool.call", sequence_index=0, tool_call=call)

    run = AgentRun(
        task_id="task-1",
        output="4",
        status="completed",
        tool_calls=[call],  # type: ignore[arg-type]
        trajectory=[event],  # type: ignore[arg-type]
        prompt_tokens=10,
        completion_tokens=20,
        latency_ms=42.0,
        metadata={"runner": "mock"},
    )
    assert run.total_tokens == 30
    assert run.tool_calls == (call,)
    assert run.trajectory == (event,)
    assert run.to_dict()["total_tokens"] == 30

    assert AgentRun(task_id="t").total_tokens is None
    assert AgentRun(task_id="t", prompt_tokens=10).total_tokens is None
    assert AgentRun(task_id="t", completion_tokens=5).total_tokens is None
    assert AgentRun(task_id="t", prompt_tokens=0, completion_tokens=0).total_tokens == 0

    with pytest.raises(ValueError):
        AgentRun(task_id="  ")
    with pytest.raises(ValueError):
        AgentRun(task_id="t", status="unknown")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        AgentRun(task_id="t", tool_calls="not-a-seq")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        AgentRun(task_id="t", tool_calls=(object(),))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AgentRun(task_id="t", prompt_tokens=-1)
    with pytest.raises(TypeError):
        AgentRun(task_id="t", prompt_tokens=True)
    with pytest.raises(ValueError):
        AgentRun(task_id="t", completion_tokens=-1)
    with pytest.raises(TypeError):
        AgentRun(task_id="t", completion_tokens=False)
    with pytest.raises(ValueError):
        AgentRun(task_id="t", latency_ms=-0.5)
    with pytest.raises(ValueError):
        AgentRun(task_id="t", latency_ms=math.nan)


def test_assertion_result_validation_and_serialization() -> None:
    evidence: dict[str, Any] = {"expected": "ok", "actual": "ok"}
    assertion = AssertionResult(
        name="exact_match",
        passed=True,
        message="Matched expected output",
        score=1.0,
        evidence=evidence,
    )
    evidence["actual"] = "tampered"
    assert assertion.evidence["actual"] == "ok"
    assert assertion.to_dict() == {
        "name": "exact_match",
        "passed": True,
        "message": "Matched expected output",
        "score": 1.0,
        "evidence": {"actual": "ok", "expected": "ok"},
    }

    assert AssertionResult(name="boundary_low", passed=False, score=0.0).score == 0.0
    assert AssertionResult(name="no_score", passed=True).score is None

    with pytest.raises(ValueError):
        AssertionResult(name="", passed=True)
    with pytest.raises(TypeError):
        AssertionResult(name="a", passed=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AssertionResult(name="a", passed=True, score=-0.01)
    with pytest.raises(ValueError):
        AssertionResult(name="a", passed=True, score=1.01)
    with pytest.raises(ValueError):
        AssertionResult(name="a", passed=True, score=math.inf)
    with pytest.raises(TypeError):
        AssertionResult(name="a", passed=True, score=True)


def test_eval_result_passed_semantics() -> None:
    pass_assert = AssertionResult(name="a1", passed=True)
    fail_assert = AssertionResult(name="a2", passed=False)

    assert EvalResult(task_id="t1", status="completed").passed is True
    assert EvalResult(task_id="t2", status="completed", assertions=(pass_assert,)).passed is True
    assert (
        EvalResult(task_id="t3", status="completed", assertions=(pass_assert, fail_assert)).passed
        is False
    )
    assert EvalResult(task_id="t4", status="failed", assertions=(pass_assert,)).passed is False
    assert EvalResult(task_id="t5", status="error", error="boom").passed is False
    assert EvalResult(task_id="t6", status="timeout", error="timed out").passed is False

    res = EvalResult(
        task_id="t1",
        status="completed",
        assertions=(pass_assert,),
        duration_ms=5.0,
        output="done",
        prompt_tokens=3,
        completion_tokens=4,
    )
    assert res.to_dict()["passed"] is True
    assert res.to_dict()["assertions"] == [pass_assert.to_dict()]


def test_eval_report_summary_and_empty_suite() -> None:
    empty = EvalReport(suite_name="empty", created_at="2026-01-01T00:00:00Z")
    assert empty.schema_version == SCHEMA_VERSION
    assert empty.total == 0
    assert empty.passed == 0
    assert empty.failed == 0
    assert empty.errors == 0
    assert empty.timeouts == 0
    assert empty.pass_rate == 0.0

    results = (
        EvalResult(task_id="t1", status="completed", assertions=(AssertionResult("ok", True),)),
        EvalResult(task_id="t2", status="completed", assertions=(AssertionResult("ok", False),)),
        EvalResult(task_id="t3", status="failed", error="assertion aborted"),
        EvalResult(task_id="t4", status="error", error="exception"),
        EvalResult(task_id="t5", status="timeout", error="exceeded timeout"),
    )
    report_a = EvalReport(
        suite_name="regression",
        created_at="2026-01-01T00:00:00Z",
        results=results,
        metadata={"b": 2, "a": 1},
    )
    report_b = EvalReport(
        suite_name="regression",
        created_at="2026-01-01T00:00:00Z",
        results=results,
        metadata={"a": 1, "b": 2},
    )

    assert report_a.total == 5
    assert report_a.passed == 1
    assert report_a.failed == 2
    assert report_a.errors == 1
    assert report_a.timeouts == 1
    assert report_a.pass_rate == pytest.approx(0.2)

    json_a = json.dumps(report_a.to_dict(), sort_keys=True)
    json_b = json.dumps(report_b.to_dict(), sort_keys=True)
    assert json_a == json_b
    assert list(report_a.to_dict()["metadata"].keys()) == ["a", "b"]
    roundtripped = json.loads(json_a)
    assert roundtripped["summary"] == {
        "total": 5,
        "passed": 1,
        "failed": 2,
        "errors": 1,
        "timeouts": 1,
        "pass_rate": 0.2,
    }

    with pytest.raises(ValueError):
        EvalReport(created_at="")
    with pytest.raises(ValueError):
        EvalReport(created_at="2026-01-01T00:00:00Z", schema_version=" ")
    with pytest.raises(FrozenInstanceError):
        report_a.suite_name = "other"  # type: ignore[misc]
