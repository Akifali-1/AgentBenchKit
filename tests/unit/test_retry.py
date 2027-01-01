"""Unit tests for EvalRunner retry and exponential backoff policies."""

from __future__ import annotations

import sys
import threading
from typing import Any

import pytest

from agentbenchkit.contracts import AgentRun, AssertionResult, Task
from agentbenchkit.runners import (
    CallableAgentAdapter,
    EvalRunner,
    RetryPolicy,
    compute_backoff_delay,
)
from agentbenchkit.runners.retry import RETRYABLE_DEFAULT_STATUSES, should_retry_status


def _contains_ok(run: AgentRun) -> AssertionResult:
    passed = "ok" in run.output.lower()
    return AssertionResult(
        name="contains_ok",
        passed=passed,
        score=1.0 if passed else 0.0,
        message="" if passed else "missing 'ok'",
    )


def test_exports_and_defaults() -> None:
    policy = RetryPolicy()
    assert policy.max_attempts == 1
    assert policy.retry_on_statuses == RETRYABLE_DEFAULT_STATUSES
    assert policy.retry_on_statuses == frozenset({"error", "timeout"})
    assert policy.base_delay_seconds == 0.0
    assert policy.backoff_multiplier == 2.0
    assert policy.max_delay_seconds is None


def test_retry_policy_coerces_statuses_and_normalizes_negative_zero() -> None:
    policy = RetryPolicy(
        max_attempts=3,
        retry_on_statuses=["error", "error"],  # type: ignore[arg-type]
        base_delay_seconds=-0.0,
        backoff_multiplier=2,
        max_delay_seconds=-0.0,
    )
    assert isinstance(policy.retry_on_statuses, frozenset)
    assert policy.retry_on_statuses == frozenset({"error"})
    assert policy.base_delay_seconds == 0.0
    assert policy.backoff_multiplier == 2.0
    assert policy.max_delay_seconds == 0.0


@pytest.mark.parametrize("bad_attempts", [0, -1, -10])
def test_invalid_max_attempts_value_error(bad_attempts: int) -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        RetryPolicy(max_attempts=bad_attempts)


@pytest.mark.parametrize("bad_attempts", [True, False, 1.5, "2"])
def test_invalid_max_attempts_type_error(bad_attempts: Any) -> None:
    with pytest.raises(TypeError, match="max_attempts"):
        RetryPolicy(max_attempts=bad_attempts)


@pytest.mark.parametrize(
    "bad_statuses",
    ["error", b"error", bytearray(b"error"), 42, None],
)
def test_invalid_retry_on_statuses_type_error(bad_statuses: Any) -> None:
    with pytest.raises(TypeError, match="retry_on_statuses"):
        RetryPolicy(retry_on_statuses=bad_statuses)


@pytest.mark.parametrize("bad_item", ["unknown", "", "ERROR", 123])
def test_invalid_retry_on_status_member_value_error(bad_item: Any) -> None:
    with pytest.raises(ValueError, match="status"):
        RetryPolicy(retry_on_statuses=frozenset({bad_item}))


@pytest.mark.parametrize("bad_delay", [-0.1, float("nan"), float("inf"), float("-inf")])
def test_invalid_base_delay_value_error(bad_delay: float) -> None:
    with pytest.raises(ValueError, match="base_delay_seconds"):
        RetryPolicy(base_delay_seconds=bad_delay)


@pytest.mark.parametrize("bad_delay", [True, False, "0.5"])
def test_invalid_base_delay_type_error(bad_delay: Any) -> None:
    with pytest.raises(TypeError, match="base_delay_seconds"):
        RetryPolicy(base_delay_seconds=bad_delay)


@pytest.mark.parametrize("bad_mult", [0.0, 0.99, -2.0, float("nan"), float("inf"), float("-inf")])
def test_invalid_backoff_multiplier_value_error(bad_mult: float) -> None:
    with pytest.raises(ValueError, match="backoff_multiplier"):
        RetryPolicy(backoff_multiplier=bad_mult)


@pytest.mark.parametrize("bad_mult", [True, False, "2.0"])
def test_invalid_backoff_multiplier_type_error(bad_mult: Any) -> None:
    with pytest.raises(TypeError, match="backoff_multiplier"):
        RetryPolicy(backoff_multiplier=bad_mult)


@pytest.mark.parametrize("bad_cap", [-1.0, float("nan"), float("inf"), float("-inf")])
def test_invalid_max_delay_value_error(bad_cap: float) -> None:
    with pytest.raises(ValueError, match="max_delay_seconds"):
        RetryPolicy(max_delay_seconds=bad_cap)


@pytest.mark.parametrize("bad_cap", [True, False, "5.0"])
def test_invalid_max_delay_type_error(bad_cap: Any) -> None:
    with pytest.raises(TypeError, match="max_delay_seconds"):
        RetryPolicy(max_delay_seconds=bad_cap)


def test_compute_backoff_delay_schedule_cap_and_overflow() -> None:
    policy = RetryPolicy(
        max_attempts=5,
        base_delay_seconds=0.5,
        backoff_multiplier=2.0,
        max_delay_seconds=1.5,
    )
    assert compute_backoff_delay(policy, 0) == 0.5
    assert compute_backoff_delay(policy, 1) == 1.0
    assert compute_backoff_delay(policy, 2) == 1.5
    assert compute_backoff_delay(policy, 3) == 1.5
    assert compute_backoff_delay(policy, 10_000) == 1.5

    uncapped = RetryPolicy(max_attempts=3, base_delay_seconds=1.0, backoff_multiplier=10.0)
    assert compute_backoff_delay(uncapped, 10_000) == sys.float_info.max

    zero_base = RetryPolicy(max_attempts=3, base_delay_seconds=0.0, backoff_multiplier=10.0)
    assert compute_backoff_delay(zero_base, 10_000) == 0.0

    overflow_mul = RetryPolicy(
        max_attempts=3,
        base_delay_seconds=1e308,
        backoff_multiplier=2.0,
    )
    assert compute_backoff_delay(overflow_mul, 1) == sys.float_info.max


@pytest.mark.parametrize("bad_index", [-1, -5])
def test_compute_backoff_delay_invalid_index_value_error(bad_index: int) -> None:
    with pytest.raises(ValueError, match="attempt_index"):
        compute_backoff_delay(RetryPolicy(), bad_index)


@pytest.mark.parametrize("bad_index", [True, False, 0.5, "0"])
def test_compute_backoff_delay_invalid_index_type_error(bad_index: Any) -> None:
    with pytest.raises(TypeError, match="attempt_index"):
        compute_backoff_delay(RetryPolicy(), bad_index)


def test_compute_backoff_delay_validates_policy_type() -> None:
    with pytest.raises(TypeError, match="policy"):
        compute_backoff_delay("not-a-policy", 0)  # type: ignore[arg-type]


def test_should_retry_status_validation_and_logic() -> None:
    policy = RetryPolicy(max_attempts=3)
    assert should_retry_status(policy, "error", 1) is True
    assert should_retry_status(policy, "timeout", 2) is True
    assert should_retry_status(policy, "error", 3) is False
    assert should_retry_status(policy, "completed", 1) is False
    assert should_retry_status(policy, "failed", 1) is False

    with pytest.raises(TypeError, match="policy"):
        should_retry_status("bad", "error", 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="status"):
        should_retry_status(policy, "bogus", 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="attempt_number"):
        should_retry_status(policy, "error", 0)


def test_runner_validates_retry_policy_and_sleep_fn() -> None:
    adapter = CallableAgentAdapter(lambda task: AgentRun(task_id=task.task_id, output="ok"))
    with pytest.raises(TypeError, match="retry_policy"):
        EvalRunner(adapter, retry_policy="bad")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="sleep_fn"):
        EvalRunner(adapter, sleep_fn="not-callable")  # type: ignore[arg-type]


def test_retry_succeeds_on_third_attempt_with_expected_backoff() -> None:
    calls = 0
    sleeps: list[float] = []

    def _flaky(task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError(f"transient failure #{calls}")
        return AgentRun(task_id=task.task_id, output="all ok")

    runner = EvalRunner(
        CallableAgentAdapter(_flaky),
        evaluators=(_contains_ok,),
        retry_policy=RetryPolicy(
            max_attempts=4,
            base_delay_seconds=0.25,
            backoff_multiplier=2.0,
            max_delay_seconds=1.0,
        ),
        sleep_fn=sleeps.append,
    )
    result, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))

    assert result.passed is True
    assert result.status == "completed"
    assert calls == 3
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


def test_retry_exhausts_max_attempts_and_returns_final_error() -> None:
    calls = 0
    sleeps: list[float] = []

    def _always_fail(_task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        raise RuntimeError(f"boom #{calls}")

    runner = EvalRunner(
        CallableAgentAdapter(_always_fail),
        retry_policy=RetryPolicy(
            max_attempts=3,
            base_delay_seconds=0.5,
            backoff_multiplier=3.0,
            max_delay_seconds=1.0,
        ),
        sleep_fn=sleeps.append,
    )
    result, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))

    assert result.status == "error"
    assert result.error == "RuntimeError: boom #3"
    assert calls == 3
    assert attempts == 3
    assert sleeps == [0.5, 1.0]


def test_retry_on_timeout_then_succeeds() -> None:
    calls = 0
    sleeps: list[float] = []
    release = threading.Event()

    def _timeout_once(task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        if calls == 1:
            release.wait(timeout=5.0)
        return AgentRun(task_id=task.task_id, output="ok")

    runner = EvalRunner(
        CallableAgentAdapter(_timeout_once),
        evaluators=(_contains_ok,),
        default_timeout_seconds=0.05,
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0.1),
        sleep_fn=sleeps.append,
    )
    try:
        result, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))
    finally:
        release.set()

    assert result.passed is True
    assert calls == 2
    assert attempts == 2
    assert sleeps == [0.1]


def test_completed_assertion_failure_and_failed_status_do_not_retry_by_default() -> None:
    sleeps: list[float] = []
    calls = {"assert_fail": 0, "status_failed": 0}

    def _adapter(task: Task) -> AgentRun:
        calls[task.task_id] += 1
        if task.task_id == "assert_fail":
            return AgentRun(task_id=task.task_id, output="nope")
        return AgentRun(task_id=task.task_id, status="failed", error="bad tool input")

    runner = EvalRunner(
        CallableAgentAdapter(_adapter),
        evaluators=(_contains_ok,),
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=1.0),
        sleep_fn=sleeps.append,
    )
    res_assert, attempts_assert = runner.run_task_with_attempts(
        Task(task_id="assert_fail", prompt="1")
    )
    res_failed, attempts_failed = runner.run_task_with_attempts(
        Task(task_id="status_failed", prompt="2")
    )

    assert res_assert.status == "completed"
    assert res_assert.passed is False
    assert attempts_assert == 1
    assert calls["assert_fail"] == 1

    assert res_failed.status == "failed"
    assert attempts_failed == 1
    assert calls["status_failed"] == 1
    assert sleeps == []


def test_zero_base_delay_skips_calling_sleep_fn() -> None:
    calls = 0

    def _fail_once(task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ValueError("once")
        return AgentRun(task_id=task.task_id, output="ok")

    def _forbid_sleep(_delay: float) -> None:
        raise AssertionError("sleep_fn must not be called when delay is 0.0")

    runner = EvalRunner(
        CallableAgentAdapter(_fail_once),
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.0),
        sleep_fn=_forbid_sleep,
    )
    result, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))

    assert result.passed is True
    assert attempts == 2


def test_explicit_retry_on_empty_statuses_disables_retry() -> None:
    calls = 0

    def _always_error(_task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        raise RuntimeError("nope")

    runner = EvalRunner(
        CallableAgentAdapter(_always_error),
        retry_policy=RetryPolicy(max_attempts=3, retry_on_statuses=frozenset()),
    )
    result, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))

    assert result.status == "error"
    assert calls == 1
    assert attempts == 1


def test_backward_compatibility_when_retry_policy_is_none() -> None:
    calls = 0

    def _always_error(_task: Task) -> AgentRun:
        nonlocal calls
        calls += 1
        raise RuntimeError("boom")

    runner = EvalRunner(CallableAgentAdapter(_always_error))
    result = runner.run_task(Task(task_id="t1", prompt="go"))
    result_pair, attempts = runner.run_task_with_attempts(Task(task_id="t1", prompt="go"))

    assert result.status == "error"
    assert result_pair.status == "error"
    assert attempts == 1
    assert calls == 2
