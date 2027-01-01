"""Unit tests for the offline evaluation runner."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

import pytest

from agentbenchkit.contracts import AgentRun, AssertionResult, Task
from agentbenchkit.runners import (
    AgentAdapter,
    CallableAgentAdapter,
    EvalRunner,
    EvaluatorFn,
)


def _contains_ok(run: AgentRun) -> AssertionResult:
    passed = "ok" in run.output.lower()
    return AssertionResult(
        name="contains_ok",
        passed=passed,
        score=1.0 if passed else 0.0,
        message="" if passed else "missing 'ok'",
    )


def _min_length(run: AgentRun) -> AssertionResult:
    passed = len(run.output) >= 2
    return AssertionResult(name="min_length", passed=passed, score=1.0 if passed else 0.0)


class _BrokenEvaluator:
    def __call__(self, _run: AgentRun) -> AssertionResult:
        raise RuntimeError("callable evaluator boom")


def test_exports_and_protocol_conformance() -> None:
    adapter = CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id, output="ok"))
    assert isinstance(adapter, AgentAdapter)

    evaluator: EvaluatorFn = _contains_ok
    runner = EvalRunner(adapter, evaluators=(evaluator,))
    result = runner.run_task(Task(task_id="t1", prompt="hi"))
    assert result.passed is True


@pytest.mark.parametrize("bad_timeout", [0, 0.0, -1.5, float("nan"), float("inf"), float("-inf")])
def test_invalid_default_timeout_raises_value_error(bad_timeout: float) -> None:
    adapter = CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id))
    with pytest.raises(ValueError):
        EvalRunner(adapter, default_timeout_seconds=bad_timeout)


@pytest.mark.parametrize("bad_timeout", [True, False, "1.0"])
def test_non_numeric_default_timeout_raises_type_error(bad_timeout: Any) -> None:
    adapter = CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id))
    with pytest.raises(TypeError):
        EvalRunner(adapter, default_timeout_seconds=bad_timeout)


def test_callable_adapter_requires_callable() -> None:
    with pytest.raises(TypeError):
        CallableAgentAdapter("not-callable")  # type: ignore[arg-type]


def test_runner_validates_suite_name_and_clock() -> None:
    adapter = CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id))
    with pytest.raises(TypeError):
        EvalRunner(adapter, suite_name=123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        EvalRunner(adapter, clock="not-callable")  # type: ignore[arg-type]


def test_all_pass_preserves_fields_and_explicit_latency() -> None:
    def _respond(task: Task) -> AgentRun:
        return AgentRun(
            task_id=task.task_id,
            output="all ok",
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=42.5,
        )

    runner = EvalRunner(
        CallableAgentAdapter(_respond),
        evaluators=(_contains_ok, _min_length),
        suite_name="smoke",
        clock=lambda: "2026-01-01T00:00:00+00:00",
    )
    report = runner.run_suite([Task(task_id="t1", prompt="check")])

    assert report.suite_name == "smoke"
    assert report.created_at == "2026-01-01T00:00:00+00:00"
    assert report.total == 1
    assert report.passed == 1
    assert report.failed == 0
    assert report.errors == 0
    assert report.timeouts == 0
    assert report.pass_rate == 1.0

    result = report.results[0]
    assert result.status == "completed"
    assert result.passed is True
    assert result.output == "all ok"
    assert result.prompt_tokens == 10
    assert result.completion_tokens == 5
    assert result.total_tokens == 15
    assert result.duration_ms == 42.5
    assert len(result.assertions) == 2


def test_explicit_zero_latency_is_preserved_and_none_uses_monotonic() -> None:
    def _respond(task: Task) -> AgentRun:
        latency = 0.0 if task.task_id == "zero" else None
        return AgentRun(task_id=task.task_id, output="ok", latency_ms=latency)

    runner = EvalRunner(CallableAgentAdapter(_respond), evaluators=(_contains_ok,))
    zero_res = runner.run_task(Task(task_id="zero", prompt="p"))
    measured_res = runner.run_task(Task(task_id="measured", prompt="p"))

    assert zero_res.duration_ms == 0.0
    assert measured_res.duration_ms is not None
    assert measured_res.duration_ms >= 0.0


def test_assertion_failure_marks_result_failed() -> None:
    runner = EvalRunner(
        CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id, output="nope")),
        evaluators=(_contains_ok, _min_length),
    )
    result = runner.run_task(Task(task_id="t1", prompt="check"))

    assert result.status == "completed"
    assert result.passed is False
    assert [a.passed for a in result.assertions] == [False, True]


def test_agent_exception_captured_without_crashing_suite() -> None:
    def _flaky(task: Task) -> AgentRun:
        if task.task_id == "boom":
            raise ValueError("adapter exploded")
        if task.task_id == "inner-timeout":
            raise TimeoutError("upstream socket timed out")
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(_flaky),
        evaluators=(_contains_ok,),
        default_timeout_seconds=1.0,
    )
    report = runner.run_suite(
        [
            Task(task_id="boom", prompt="1"),
            Task(task_id="inner-timeout", prompt="2"),
            Task(task_id="ok-task", prompt="3"),
        ]
    )

    assert report.total == 3
    assert report.errors == 2
    assert report.timeouts == 0
    assert report.passed == 1

    boom_res = report.results[0]
    assert boom_res.status == "error"
    assert boom_res.error == "ValueError: adapter exploded"
    assert boom_res.duration_ms is not None and boom_res.duration_ms >= 0.0

    inner_timeout_res = report.results[1]
    assert inner_timeout_res.status == "error"
    assert inner_timeout_res.error == "TimeoutError: upstream socket timed out"

    assert report.results[2].passed is True


def test_evaluator_exception_and_wrong_return_type_captured() -> None:
    def _exploding_eval(_run: AgentRun) -> AssertionResult:
        raise ZeroDivisionError("division by zero")

    def _bad_return_eval(_run: AgentRun) -> Any:
        return {"passed": True}

    runner = EvalRunner(
        CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id, output="ok")),
        evaluators=(_exploding_eval, _BrokenEvaluator(), _bad_return_eval, _contains_ok),
    )
    result = runner.run_task(Task(task_id="t1", prompt="check"))

    assert result.status == "completed"
    assert result.passed is False
    assert len(result.assertions) == 4

    assert result.assertions[0].name == "_exploding_eval"
    assert result.assertions[0].passed is False
    assert result.assertions[0].score == 0.0
    assert result.assertions[0].message == "evaluator error: ZeroDivisionError: division by zero"

    assert result.assertions[1].name == "_BrokenEvaluator[1]"
    assert result.assertions[1].passed is False
    assert result.assertions[1].score == 0.0
    assert result.assertions[1].message == "evaluator error: RuntimeError: callable evaluator boom"

    assert result.assertions[2].name == "_bad_return_eval"
    assert result.assertions[2].passed is False
    assert result.assertions[2].score == 0.0
    assert "evaluator error: TypeError:" in result.assertions[2].message

    assert result.assertions[3].name == "contains_ok"
    assert result.assertions[3].passed is True


def test_timeout_does_not_stall_suite_and_releases_cleanly() -> None:
    release = threading.Event()
    started = threading.Event()

    def _hang_then_ok(task: Task) -> AgentRun:
        if task.task_id == "slow":
            started.set()
            release.wait(timeout=5.0)
            return AgentRun(task_id=task.task_id, output="late")
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(_hang_then_ok),
        evaluators=(_contains_ok,),
        default_timeout_seconds=0.05,
        clock=lambda: "2026-01-01T00:00:00+00:00",
    )
    try:
        report = runner.run_suite(
            [
                Task(task_id="slow", prompt="wait"),
                Task(task_id="fast", prompt="now"),
            ]
        )
        assert started.is_set()
    finally:
        release.set()

    assert report.total == 2
    assert report.timeouts == 1
    assert report.passed == 1
    assert report.failed == 0
    assert report.errors == 0
    assert report.results[0].status == "timeout"
    assert report.results[0].duration_ms is not None and report.results[0].duration_ms >= 0.0
    assert "0.05" in (report.results[0].error or "")
    assert report.results[1].passed is True


def test_task_timeout_overrides_default_timeout() -> None:
    release = threading.Event()

    def _slow_default(task: Task) -> AgentRun:
        release.wait(timeout=5.0)
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(_slow_default),
        default_timeout_seconds=10.0,
    )
    try:
        result = runner.run_task(Task(task_id="short", prompt="p", timeout_seconds=0.05))
    finally:
        release.set()

    assert result.status == "timeout"
    assert "0.05" in (result.error or "")


def test_wrong_return_type_and_mismatched_task_id() -> None:
    def _bad_adapter(task: Task) -> Any:
        if task.task_id == "wrong-type":
            return "not an AgentRun"
        return AgentRun(task_id="different-id", output="ok")

    runner = EvalRunner(CallableAgentAdapter(_bad_adapter), evaluators=(_contains_ok,))
    report = runner.run_suite(
        [
            Task(task_id="wrong-type", prompt="1"),
            Task(task_id="expected-id", prompt="2"),
        ]
    )

    assert report.errors == 2
    assert report.results[0].status == "error"
    assert "AgentRun" in (report.results[0].error or "")
    assert "str" in (report.results[0].error or "")
    assert report.results[1].status == "error"
    assert "different-id" in (report.results[1].error or "")
    assert "expected-id" in (report.results[1].error or "")
    assert report.results[1].output == ""


def test_non_completed_agent_run_skips_evaluators_and_preserves_status() -> None:
    eval_called = False

    def _spy(run: AgentRun) -> AssertionResult:
        nonlocal eval_called
        eval_called = True
        return _contains_ok(run)

    runner = EvalRunner(
        CallableAgentAdapter(
            lambda task: AgentRun(
                task_id=task.task_id,
                status="failed",
                output="partial",
                error="tool failed",
                prompt_tokens=3,
                completion_tokens=4,
            )
        ),
        evaluators=(_spy,),
    )
    result = runner.run_task(Task(task_id="t1", prompt="p"))

    assert eval_called is False
    assert result.status == "failed"
    assert result.passed is False
    assert result.error == "tool failed"
    assert result.output == "partial"
    assert result.total_tokens == 7
    assert result.assertions == ()


def test_empty_suite_and_default_utc_clock() -> None:
    runner = EvalRunner(CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id)))
    report = runner.run_suite(())

    assert report.total == 0
    assert report.passed == 0
    assert report.failed == 0
    assert report.errors == 0
    assert report.timeouts == 0
    assert report.pass_rate == 0.0
    parsed = datetime.fromisoformat(report.created_at)
    assert parsed.tzinfo is not None


def test_sequential_order_and_summary_math() -> None:
    order: list[str] = []

    def _ordered(task: Task) -> AgentRun:
        order.append(task.task_id)
        if task.task_id == "fail":
            return AgentRun(task_id=task.task_id, output="no")
        if task.task_id == "err":
            raise RuntimeError("boom")
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(_ordered),
        evaluators=(_contains_ok,),
        clock=lambda: "2026-01-01T00:00:00+00:00",
    )
    tasks = [
        Task(task_id="pass-1", prompt="1"),
        Task(task_id="fail", prompt="2"),
        Task(task_id="err", prompt="3"),
        Task(task_id="pass-2", prompt="4"),
    ]
    report = runner.run_suite(tasks)

    assert order == ["pass-1", "fail", "err", "pass-2"]
    assert [r.task_id for r in report.results] == order
    assert report.total == 4
    assert report.passed == 2
    assert report.failed == 1
    assert report.errors == 1
    assert report.timeouts == 0
    assert report.pass_rate == 0.5
