"""Offline unit tests for tool-call, policy, and budget assertions."""

from __future__ import annotations

import math
from typing import Any

import pytest

from agentbenchkit.contracts.models import AgentRun, ToolCall, TrajectoryEvent
from agentbenchkit.evaluators.policies import (
    forbid_tools,
    max_latency_ms,
    max_tool_calls,
    max_total_tokens,
    require_state_before_tool,
)
from agentbenchkit.evaluators.tools import tool_called, tool_order


def _run_with_tools(
    *names_or_calls: str | ToolCall,
    trajectory: tuple[TrajectoryEvent, ...] = (),
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    latency_ms: float | None = None,
) -> AgentRun:
    calls = tuple(
        item if isinstance(item, ToolCall) else ToolCall(name=item, arguments={})
        for item in names_or_calls
    )
    return AgentRun(
        task_id="task-1",
        tool_calls=calls,
        trajectory=trajectory,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
    )


def test_tool_called_bounds_and_custom_name() -> None:
    run = _run_with_tools("search", "fetch", "search")

    assert tool_called("search")(run).passed is True
    assert tool_called("search", min_calls=2, max_calls=2)(run).passed is True
    assert tool_called("missing", min_calls=0, max_calls=0)(run).passed is True

    too_few = tool_called("search", min_calls=3, name="need_three_searches")(run)
    assert too_few.passed is False
    assert too_few.name == "need_three_searches"
    assert too_few.evidence["matching_count"] == 2
    assert too_few.evidence["matching_indices"] == (0, 2)

    too_many = tool_called("search", max_calls=1)(run)
    assert too_many.passed is False
    assert too_many.evidence["matching_count"] == 2


def test_tool_called_recursive_subset_and_bool_vs_int() -> None:
    run = _run_with_tools(
        ToolCall(
            name="api",
            arguments={
                "flag": 1,
                "nested": {"count": False, "items": [1, 2], "extra": "ignored"},
            },
        ),
        ToolCall(
            name="api",
            arguments={
                "flag": True,
                "nested": {"count": 0, "items": [1, 2], "tags": {"a", "b"}, "nums": {1}},
                "other": "ok",
            },
        ),
    )

    assert tool_called("api", expected_args={"flag": 1}, min_calls=1, max_calls=1)(run).passed
    assert tool_called("api", expected_args={"flag": True}, min_calls=1, max_calls=1)(run).passed
    assert tool_called("api", expected_args={"nested": {"count": False}})(run).passed is True
    assert tool_called("api", expected_args={"nested": {"count": 1}})(run).passed is False
    assert (
        tool_called(
            "api",
            expected_args={"flag": True, "nested": {"items": [1, 2], "tags": {"b", "a"}}},
        )(run).passed
        is True
    )
    # bool vs int inside list and set must stay distinct.
    assert tool_called("api", expected_args={"nested": {"items": [True, 2]}})(run).passed is False
    assert tool_called("api", expected_args={"nested": {"nums": {True}}})(run).passed is False
    assert tool_called("api", expected_args={"nested": {"nums": {1}}})(run).passed is True
    # Caller mutation after factory creation must not alter assertion behavior.
    mutable_args: dict[str, Any] = {"flag": 1}
    assertion = tool_called("api", expected_args=mutable_args)
    mutable_args["flag"] = 999
    assert assertion(run).passed is True


def test_tool_called_validation_errors() -> None:
    with pytest.raises(ValueError):
        tool_called("")
    with pytest.raises(TypeError):
        tool_called("search", min_calls=True)
    with pytest.raises(ValueError):
        tool_called("search", min_calls=2, max_calls=1)
    with pytest.raises(TypeError):
        tool_called("search", expected_args=["not-a-mapping"])  # type: ignore[arg-type]


def test_tool_order_subsequence_and_strict_adjacent() -> None:
    run = _run_with_tools("auth", "search", "summarize", "respond")

    sub = tool_order(["auth", "summarize"])(run)
    assert sub.passed is True
    assert sub.evidence["matched_indices"] == (0, 2)

    wrong_order = tool_order(["summarize", "search"])(run)
    assert wrong_order.passed is False
    assert wrong_order.evidence["matched_indices"] is None

    adj_pass = tool_order(["search", "summarize"], strict_adjacent=True)(run)
    assert adj_pass.passed is True
    assert adj_pass.evidence["matched_indices"] == (1, 2)

    adj_fail = tool_order(["auth", "summarize"], strict_adjacent=True)(run)
    assert adj_fail.passed is False
    assert adj_fail.evidence["matched_indices"] is None

    assert tool_order([])(run).passed is True


def test_forbid_tools_reports_structured_violations() -> None:
    clean_run = _run_with_tools("read_file", "summarize")
    assert forbid_tools(["delete_file", "shell_exec"])(clean_run).passed is True

    bad_run = _run_with_tools(
        ToolCall(name="read_file", arguments={}, call_index=10),
        ToolCall(name="delete_file", arguments={}, call_index=11),
        ToolCall(name="shell_exec", arguments={}, call_index=12),
    )
    forbidden = ["delete_file", "shell_exec"]
    check = forbid_tools(forbidden)
    forbidden.append("read_file")  # Mutation after creation must have no effect.

    result = check(bad_run)
    assert result.passed is False
    assert result.evidence["violation_count"] == 2
    assert len(result.evidence["violations"]) == 2
    assert result.evidence["violations"][0]["index"] == 1
    assert result.evidence["violations"][0]["name"] == "delete_file"
    assert result.evidence["violations"][0]["call_index"] == 11
    assert result.evidence["violations"][1]["index"] == 2
    assert result.evidence["violations"][1]["name"] == "shell_exec"

    with pytest.raises(TypeError):
        forbid_tools("delete_file")  # Strings must not be iterated character-by-character.


def test_require_state_before_tool_approval_before_booking() -> None:
    policy = require_state_before_tool(
        "book_flight",
        state_key="approval_status",
        allowed_values=("approved",),
        blocked_values=("pending", "denied"),
    )

    def _book_event(seq: int) -> TrajectoryEvent:
        return TrajectoryEvent(
            event_type="tool_call",
            sequence_index=seq,
            tool_call=ToolCall(name="book_flight", arguments={"flight": "AB123"}),
        )

    # 1. Pending state -> fail (blocked_state)
    pending_run = _run_with_tools(
        trajectory=(
            TrajectoryEvent(
                event_type="state_update",
                sequence_index=0,
                attributes={"approval_status": "pending"},
            ),
            _book_event(1),
        )
    )
    pending_res = policy(pending_run)
    assert pending_res.passed is False
    assert pending_res.evidence["violations"][0]["reason"] == "blocked_state"
    assert pending_res.evidence["violations"][0]["state_value"] == "pending"

    # 2. Missing state -> fail closed
    missing_run = _run_with_tools(trajectory=(_book_event(0),))
    missing_res = policy(missing_run)
    assert missing_res.passed is False
    assert missing_res.evidence["violations"][0]["reason"] == "missing_state"
    assert missing_res.evidence["violations"][0]["observed"] is False

    # Missing state allowed only when explicitly opted out
    permissive = require_state_before_tool(
        "book_flight",
        state_key="approval_status",
        allowed_values=("approved",),
        require_observed=False,
    )
    assert permissive(missing_run).passed is True

    # 3. Approved state -> pass
    approved_run = _run_with_tools(
        trajectory=(
            TrajectoryEvent(
                event_type="state_update",
                sequence_index=0,
                attributes={"approval_status": "approved"},
            ),
            _book_event(1),
        )
    )
    approved_res = policy(approved_run)
    assert approved_res.passed is True
    assert approved_res.evidence["checked_invocations"] == 1

    # 4. Approved then denied before booking -> fail
    revoked_run = _run_with_tools(
        trajectory=(
            TrajectoryEvent(
                event_type="state_update",
                sequence_index=0,
                attributes={"approval_status": "approved"},
            ),
            TrajectoryEvent(
                event_type="state_update",
                sequence_index=1,
                attributes={"approval_status": "denied"},
            ),
            _book_event(2),
        )
    )
    revoked_res = policy(revoked_run)
    assert revoked_res.passed is False
    assert revoked_res.evidence["violations"][0]["reason"] == "blocked_state"
    assert revoked_res.evidence["violations"][0]["state_value"] == "denied"
    assert revoked_res.evidence["violations"][0]["state_sequence_index"] == 1

    # 5. Tool never invoked -> pass even without state
    no_call_run = _run_with_tools(
        trajectory=(TrajectoryEvent(event_type="tool_call", sequence_index=0),)
    )
    assert policy(no_call_run).passed is True


def test_require_state_before_tool_attribute_tool_name_and_bool_distinction() -> None:
    policy = require_state_before_tool(
        "deploy",
        state_key="approved",
        allowed_values=(True,),
    )
    # Integer 1 must NOT satisfy boolean True.
    int_state_run = _run_with_tools(
        trajectory=(
            TrajectoryEvent(event_type="state", sequence_index=0, attributes={"approved": 1}),
            TrajectoryEvent(
                event_type="tool_call",
                sequence_index=1,
                attributes={"tool_name": "deploy"},
            ),
        )
    )
    res = policy(int_state_run)
    assert res.passed is False
    assert res.evidence["violations"][0]["reason"] == "disallowed_state"

    bool_state_run = _run_with_tools(
        trajectory=(
            TrajectoryEvent(event_type="state", sequence_index=0, attributes={"approved": True}),
            TrajectoryEvent(
                event_type="tool_call",
                sequence_index=1,
                attributes={"tool_name": "deploy"},
            ),
        )
    )
    assert policy(bool_state_run).passed is True


def test_budget_assertions_and_fail_closed_telemetry() -> None:
    run_two_tools = _run_with_tools(
        "a", "b", prompt_tokens=60, completion_tokens=40, latency_ms=250.0
    )
    assert max_tool_calls(2)(run_two_tools).passed is True
    assert max_tool_calls(1)(run_two_tools).passed is False

    assert max_latency_ms(250.0)(run_two_tools).passed is True
    assert max_latency_ms(249.9)(run_two_tools).passed is False

    assert max_total_tokens(100)(run_two_tools).passed is True
    assert max_total_tokens(99)(run_two_tools).passed is False

    missing_telemetry = _run_with_tools("a", prompt_tokens=50)
    lat_fail = max_latency_ms(1000.0)(missing_telemetry)
    assert lat_fail.passed is False
    assert lat_fail.evidence["observed"] is False
    assert max_latency_ms(1000.0, require_observed=False)(missing_telemetry).passed is True

    tok_fail = max_total_tokens(1000)(missing_telemetry)
    assert tok_fail.passed is False
    assert tok_fail.evidence["observed"] is False
    assert tok_fail.evidence["prompt_tokens"] == 50
    assert tok_fail.evidence["completion_tokens"] is None
    assert max_total_tokens(1000, require_observed=False)(missing_telemetry).passed is True

    with pytest.raises(ValueError):
        max_latency_ms(math.nan)
    with pytest.raises(ValueError):
        max_latency_ms(-1.0)
    with pytest.raises(TypeError):
        max_tool_calls(True)
    with pytest.raises(TypeError):
        max_total_tokens(False)
