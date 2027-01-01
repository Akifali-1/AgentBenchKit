"""Unit tests for bounded concurrent task execution in EvalRunner.run_suite."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

import agentbenchkit.runners.runner as runner_module
from agentbenchkit.contracts import AgentRun, AssertionResult, Task
from agentbenchkit.runners import CallableAgentAdapter, EvalRunner, RetryPolicy


def _contains_ok(run: AgentRun) -> AssertionResult:
    passed = "ok" in run.output.lower()
    return AssertionResult(
        name="contains_ok",
        passed=passed,
        score=1.0 if passed else 0.0,
        message="" if passed else "missing 'ok'",
    )


def _fixed_clock() -> str:
    return "2027-01-01T00:00:00+00:00"


@pytest.mark.parametrize("bad_workers", [True, False, "2", 1.5, None])
def test_run_suite_invalid_max_workers_type_error(bad_workers: Any) -> None:
    runner = EvalRunner(
        CallableAgentAdapter(lambda t: AgentRun(task_id=t.task_id, output="ok")),
        clock=_fixed_clock,
    )
    with pytest.raises(TypeError, match="max_workers"):
        runner.run_suite([], max_workers=bad_workers)


@pytest.mark.parametrize("bad_workers", [0, -1, -10])
def test_run_suite_invalid_max_workers_value_error(bad_workers: int) -> None:
    runner = EvalRunner(
        CallableAgentAdapter(lambda t: AgentRun(task_id=t.task_id, output="ok")),
        clock=_fixed_clock,
    )
    with pytest.raises(ValueError, match="max_workers"):
        runner.run_suite([], max_workers=bad_workers)


def test_run_suite_default_is_sequential_on_caller_thread() -> None:
    caller_thread = threading.get_ident()
    seen_threads: list[int] = []
    seen_order: list[str] = []

    def adapter_fn(task: Task) -> AgentRun:
        seen_threads.append(threading.get_ident())
        seen_order.append(task.task_id)
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        suite_name="seq",
        clock=_fixed_clock,
    )
    tasks = [Task(task_id="t0", prompt="p0"), Task(task_id="t1", prompt="p1")]
    report = runner.run_suite(tasks)

    assert report.suite_name == "seq"
    assert report.created_at == _fixed_clock()
    assert [r.task_id for r in report.results] == ["t0", "t1"]
    assert seen_order == ["t0", "t1"]
    assert seen_threads == [caller_thread, caller_thread]


@pytest.mark.parametrize("max_workers", [1, 4])
def test_run_suite_empty_and_single_task_skip_thread_pool(
    monkeypatch: pytest.MonkeyPatch,
    max_workers: int,
) -> None:
    pool_created = False

    def fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal pool_created
        pool_created = True
        raise AssertionError("ThreadPoolExecutor should not be created")

    monkeypatch.setattr(runner_module, "ThreadPoolExecutor", fail_if_called)

    caller_thread = threading.get_ident()
    seen_threads: list[int] = []

    def adapter_fn(task: Task) -> AgentRun:
        seen_threads.append(threading.get_ident())
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        suite_name="small",
        clock=_fixed_clock,
    )

    empty_report = runner.run_suite([], max_workers=max_workers)
    assert empty_report.results == ()
    assert empty_report.suite_name == "small"
    assert empty_report.created_at == _fixed_clock()

    single_report = runner.run_suite(
        [Task(task_id="solo", prompt="only one")],
        max_workers=max_workers,
    )
    assert [r.task_id for r in single_report.results] == ["solo"]
    assert seen_threads == [caller_thread]
    assert not pool_created


def test_run_suite_executes_concurrently_with_barrier() -> None:
    barrier = threading.Barrier(2, timeout=2.0)

    def adapter_fn(task: Task) -> AgentRun:
        barrier.wait()
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        clock=_fixed_clock,
    )
    tasks = [Task(task_id="t0", prompt="p0"), Task(task_id="t1", prompt="p1")]
    report = runner.run_suite(tasks, max_workers=2)

    assert [r.task_id for r in report.results] == ["t0", "t1"]
    assert all(r.status == "completed" and r.passed for r in report.results)


def test_run_suite_caps_pool_size_to_task_count_and_max_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed_max_workers: list[int | None] = []
    real_executor = ThreadPoolExecutor

    def spy_executor(max_workers: int | None = None) -> ThreadPoolExecutor:
        observed_max_workers.append(max_workers)
        return real_executor(max_workers=max_workers)

    monkeypatch.setattr(runner_module, "ThreadPoolExecutor", spy_executor)

    lock = threading.Lock()
    active = 0
    peak_active = 0
    barrier = threading.Barrier(2, timeout=2.0)

    def adapter_fn(task: Task) -> AgentRun:
        nonlocal active, peak_active
        with lock:
            active += 1
            peak_active = max(peak_active, active)
        try:
            barrier.wait()
            return AgentRun(task_id=task.task_id, output="ok")
        finally:
            with lock:
                active -= 1

    runner = EvalRunner(CallableAgentAdapter(adapter_fn), clock=_fixed_clock)

    # max_workers exceeds len(tasks): pool size should be capped to len(tasks) == 2.
    report_two = runner.run_suite(
        [Task(task_id="a", prompt="1"), Task(task_id="b", prompt="2")],
        max_workers=10,
    )
    assert [r.task_id for r in report_two.results] == ["a", "b"]

    # len(tasks) exceeds max_workers: pool size should stay capped at 2.
    report_four = runner.run_suite(
        [Task(task_id=f"t{i}", prompt=str(i)) for i in range(4)],
        max_workers=2,
    )
    assert [r.task_id for r in report_four.results] == ["t0", "t1", "t2", "t3"]
    assert observed_max_workers == [2, 2]
    assert peak_active == 2


def test_run_suite_preserves_input_order_when_tasks_finish_out_of_order() -> None:
    task1_done = threading.Event()
    completion_lock = threading.Lock()
    completion_order: list[str] = []

    def adapter_fn(task: Task) -> AgentRun:
        if task.task_id == "t0":
            assert task1_done.wait(timeout=2.0), "t1 did not finish in time"
            with completion_lock:
                completion_order.append("t0")
            return AgentRun(task_id="t0", output="ok slow")

        with completion_lock:
            completion_order.append("t1")
        task1_done.set()
        return AgentRun(task_id="t1", output="ok fast")

    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        clock=_fixed_clock,
    )
    tasks = [Task(task_id="t0", prompt="slow"), Task(task_id="t1", prompt="fast")]
    report = runner.run_suite(tasks, max_workers=2)

    assert completion_order == ["t1", "t0"]
    assert [r.task_id for r in report.results] == ["t0", "t1"]
    assert [r.output for r in report.results] == ["ok slow", "ok fast"]


def test_run_suite_isolates_errors_and_timeouts_when_concurrent() -> None:
    release_timeout = threading.Event()

    def adapter_fn(task: Task) -> AgentRun:
        if task.task_id == "t_err":
            raise RuntimeError("boom")
        if task.task_id == "t_timeout":
            release_timeout.wait(timeout=2.0)
            return AgentRun(task_id="t_timeout", output="ok late")
        return AgentRun(task_id="t_ok", output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        clock=_fixed_clock,
    )
    tasks = [
        Task(task_id="t_ok", prompt="ok"),
        Task(task_id="t_err", prompt="err"),
        Task(task_id="t_timeout", prompt="slow", timeout_seconds=0.05),
    ]
    try:
        report = runner.run_suite(tasks, max_workers=3)
    finally:
        release_timeout.set()

    assert [r.task_id for r in report.results] == ["t_ok", "t_err", "t_timeout"]
    assert [r.status for r in report.results] == ["completed", "error", "timeout"]
    assert report.results[0].passed
    assert report.results[1].error == "RuntimeError: boom"
    assert report.results[2].error is not None
    assert "timeout" in report.results[2].error


def test_run_suite_retry_policy_works_with_concurrency() -> None:
    lock = threading.Lock()
    attempts: dict[str, int] = {}
    recorded_delays: list[float] = []
    barrier = threading.Barrier(2, timeout=2.0)

    def sleep_fn(delay: float) -> None:
        with lock:
            recorded_delays.append(delay)

    def adapter_fn(task: Task) -> AgentRun:
        with lock:
            count = attempts.get(task.task_id, 0) + 1
            attempts[task.task_id] = count
        if count == 1:
            barrier.wait()
        if task.task_id == "t_flaky" and count == 1:
            raise RuntimeError("transient")
        return AgentRun(task_id=task.task_id, output="ok")

    policy = RetryPolicy(
        max_attempts=3,
        base_delay_seconds=0.01,
        backoff_multiplier=2.0,
    )
    runner = EvalRunner(
        CallableAgentAdapter(adapter_fn),
        evaluators=(_contains_ok,),
        retry_policy=policy,
        sleep_fn=sleep_fn,
        clock=_fixed_clock,
    )
    tasks = [Task(task_id="t_flaky", prompt="flaky"), Task(task_id="t_ok", prompt="ok")]
    report = runner.run_suite(tasks, max_workers=2)

    assert [r.task_id for r in report.results] == ["t_flaky", "t_ok"]
    assert all(r.status == "completed" and r.passed for r in report.results)
    assert attempts == {"t_flaky": 2, "t_ok": 1}
    assert recorded_delays == [0.01]
