"""Deterministic, offline evaluation runner with cross-platform timeouts."""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from datetime import UTC, datetime
from typing import Protocol, TypeAlias, cast, runtime_checkable

from agentbenchkit.contracts import AgentRun, AssertionResult, EvalReport, EvalResult, Task
from agentbenchkit.runners.retry import (
    RetryPolicy,
    compute_backoff_delay,
    should_retry_status,
)

__all__ = [
    "AgentAdapter",
    "CallableAgentAdapter",
    "EvalRunner",
    "EvaluatorFn",
]

EvaluatorFn: TypeAlias = Callable[[AgentRun], AssertionResult]


def _default_clock() -> str:
    return datetime.now(UTC).isoformat()


def _validate_timeout(value: float | None, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    if result <= 0.0:
        raise ValueError(f"{field_name} must be positive, got {value}")
    return result


def _validate_max_workers(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"max_workers must be an int, got {type(value).__name__}")
    if value < 1:
        raise ValueError(f"max_workers must be >= 1, got {value}")
    return value


def _elapsed_ms(start: float) -> float:
    return max(0.0, (time.monotonic() - start) * 1000.0)


def _evaluator_name(evaluator: EvaluatorFn, index: int) -> str:
    name = getattr(evaluator, "__name__", None)
    if isinstance(name, str) and name.strip():
        return name
    cls_name = type(evaluator).__name__
    if cls_name.strip():
        return f"{cls_name}[{index}]"
    return f"evaluator[{index}]"


@runtime_checkable
class AgentAdapter(Protocol):
    """Protocol implemented by synchronous agent adapters under evaluation."""

    def run(self, task: Task) -> AgentRun:
        """Execute the agent against ``task`` and return its ``AgentRun``."""
        ...


class CallableAgentAdapter:
    """Adapt a plain ``Callable[[Task], AgentRun]`` to the ``AgentAdapter`` protocol."""

    def __init__(self, fn: Callable[[Task], AgentRun]) -> None:
        if not callable(fn):
            raise TypeError(f"fn must be callable, got {type(fn).__name__}")
        self._fn = fn

    def run(self, task: Task) -> AgentRun:
        """Invoke the wrapped callable with ``task``."""
        return self._fn(task)


class EvalRunner:
    """Execute evaluation tasks against an adapter and evaluators."""

    def __init__(
        self,
        adapter: AgentAdapter,
        *,
        evaluators: Sequence[EvaluatorFn] = (),
        default_timeout_seconds: float | None = None,
        suite_name: str = "",
        clock: Callable[[], str] | None = None,
        retry_policy: RetryPolicy | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        if not isinstance(suite_name, str):
            raise TypeError(f"suite_name must be a string, got {type(suite_name).__name__}")
        if clock is not None and not callable(clock):
            raise TypeError(f"clock must be callable, got {type(clock).__name__}")
        if retry_policy is not None and not isinstance(retry_policy, RetryPolicy):
            raise TypeError(
                f"retry_policy must be a RetryPolicy or None, got {type(retry_policy).__name__}"
            )
        if sleep_fn is not None and not callable(sleep_fn):
            raise TypeError(f"sleep_fn must be callable, got {type(sleep_fn).__name__}")
        self._adapter = adapter
        self._evaluators: tuple[EvaluatorFn, ...] = tuple(evaluators)
        self._default_timeout_seconds = _validate_timeout(
            default_timeout_seconds,
            "default_timeout_seconds",
        )
        self._suite_name = suite_name
        self._clock: Callable[[], str] = _default_clock if clock is None else clock
        self._retry_policy: RetryPolicy | None = retry_policy
        self._sleep_fn: Callable[[float], None] = time.sleep if sleep_fn is None else sleep_fn

    def run_task(self, task: Task) -> EvalResult:
        """Run a single task, enforce timeout, capture errors, and run evaluators.

        Timeouts are enforced cross-platform using a single-worker
        ``ThreadPoolExecutor`` and ``concurrent.futures.wait`` rather than
        POSIX-only signals.

        Note on Python thread cancellation: Python cannot forcibly kill a running
        thread from outside. When a task exceeds its timeout, ``EvalRunner``
        calls ``executor.shutdown(wait=False, cancel_futures=True)`` and returns
        a ``status="timeout"`` result immediately so the suite is not stalled,
        but the timed-out worker thread continues running until the adapter call
        returns on its own.

        Evaluators run only when the adapter returns an ``AgentRun`` whose
        ``task_id`` matches ``task.task_id`` and whose ``status`` is
        ``"completed"``. Exceptions raised by evaluators are captured into
        failed ``AssertionResult`` entries so one broken assertion does not
        abort the task or suite.

        When ``retry_policy`` is configured with ``max_attempts > 1``, retryable
        statuses (``"error"`` and ``"timeout"`` by default) are retried with
        exponential backoff.
        """
        result, _ = self.run_task_with_attempts(task)
        return result

    def run_task_with_attempts(self, task: Task) -> tuple[EvalResult, int]:
        """Run a single task with configured retries and return ``(result, attempts_used)``.

        When ``retry_policy`` is ``None`` or ``max_attempts == 1``, the task is
        executed once. Otherwise, statuses accepted by ``should_retry_status``
        are retried up to ``max_attempts`` times, sleeping
        ``compute_backoff_delay(policy, attempt - 1)`` before the next attempt
        only when the delay is greater than ``0.0``.
        """
        policy = self._retry_policy
        if policy is None or policy.max_attempts == 1:
            return self._run_task_once(task), 1

        attempt = 1
        while True:
            result = self._run_task_once(task)
            if not should_retry_status(policy, result.status, attempt):
                return result, attempt
            delay = compute_backoff_delay(policy, attempt - 1)
            if delay > 0.0:
                self._sleep_fn(delay)
            attempt += 1

    def _run_task_once(self, task: Task) -> EvalResult:
        timeout_seconds = (
            task.timeout_seconds
            if task.timeout_seconds is not None
            else self._default_timeout_seconds
        )
        start = time.monotonic()

        raw_run: object
        if timeout_seconds is None:
            try:
                raw_run = self._adapter.run(task)
            except Exception as exc:
                return EvalResult(
                    task_id=task.task_id,
                    status="error",
                    duration_ms=_elapsed_ms(start),
                    error=f"{type(exc).__name__}: {exc}",
                )
        else:
            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(self._adapter.run, task)
            done, _ = wait((future,), timeout=timeout_seconds)
            if future not in done:
                executor.shutdown(wait=False, cancel_futures=True)
                return EvalResult(
                    task_id=task.task_id,
                    status="timeout",
                    duration_ms=_elapsed_ms(start),
                    error=f"task exceeded timeout of {timeout_seconds}s",
                )
            try:
                raw_run = future.result()
            except Exception as exc:
                executor.shutdown(wait=True)
                return EvalResult(
                    task_id=task.task_id,
                    status="error",
                    duration_ms=_elapsed_ms(start),
                    error=f"{type(exc).__name__}: {exc}",
                )
            executor.shutdown(wait=True)

        raw_obj: object = cast(object, raw_run)
        if not isinstance(raw_obj, AgentRun):
            return EvalResult(
                task_id=task.task_id,
                status="error",
                duration_ms=_elapsed_ms(start),
                error=f"adapter must return AgentRun, got {type(raw_obj).__name__}",
            )
        run = raw_obj

        if run.task_id != task.task_id:
            return EvalResult(
                task_id=task.task_id,
                status="error",
                duration_ms=_elapsed_ms(start),
                error=f"adapter returned task_id {run.task_id!r}, expected {task.task_id!r}",
            )

        duration_ms = run.latency_ms if run.latency_ms is not None else _elapsed_ms(start)

        if run.status != "completed":
            return EvalResult(
                task_id=task.task_id,
                status=run.status,
                duration_ms=duration_ms,
                error=run.error,
                output=run.output,
                prompt_tokens=run.prompt_tokens,
                completion_tokens=run.completion_tokens,
            )

        assertions = self._run_evaluators(run)
        return EvalResult(
            task_id=task.task_id,
            status="completed",
            assertions=assertions,
            duration_ms=duration_ms,
            error=run.error,
            output=run.output,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
        )

    def _run_evaluators(self, run: AgentRun) -> tuple[AssertionResult, ...]:
        assertions: list[AssertionResult] = []
        for index, evaluator in enumerate(self._evaluators):
            try:
                assertion = evaluator(run)
            except Exception as exc:
                assertions.append(
                    AssertionResult(
                        name=_evaluator_name(evaluator, index),
                        passed=False,
                        score=0.0,
                        message=f"evaluator error: {type(exc).__name__}: {exc}",
                    )
                )
            else:
                assertion_obj: object = cast(object, assertion)
                if not isinstance(assertion_obj, AssertionResult):
                    assertions.append(
                        AssertionResult(
                            name=_evaluator_name(evaluator, index),
                            passed=False,
                            score=0.0,
                            message=(
                                "evaluator error: TypeError: evaluator must return "
                                f"AssertionResult, got {type(assertion_obj).__name__}"
                            ),
                        )
                    )
                else:
                    assertions.append(assertion_obj)
        return tuple(assertions)

    def run_suite(self, tasks: Sequence[Task], *, max_workers: int = 1) -> EvalReport:
        """Execute ``tasks`` and return an ``EvalReport`` in input order.

        When ``max_workers == 1`` (the default) or ``len(tasks) <= 1``, tasks
        run sequentially on the caller thread with no thread pool overhead.
        When ``max_workers > 1`` and ``len(tasks) > 1``, up to
        ``min(max_workers, len(tasks))`` worker threads execute ``run_task``
        concurrently while preserving the original ``tasks`` order in
        ``EvalReport.results``.

        ``run_task`` only reads immutable attributes on ``self``; callers using
        ``max_workers > 1`` are responsible for thread safety of their adapter,
        evaluators, and ``sleep_fn``.
        """
        validated_workers = _validate_max_workers(max_workers)
        if validated_workers == 1 or len(tasks) <= 1:
            results = tuple(self.run_task(task) for task in tasks)
        else:
            worker_count = min(validated_workers, len(tasks))
            ordered: list[EvalResult | None] = [None] * len(tasks)
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                future_to_index = {
                    executor.submit(self.run_task, task): idx for idx, task in enumerate(tasks)
                }
                for future in as_completed(future_to_index):
                    ordered[future_to_index[future]] = future.result()

            collected: list[EvalResult] = []
            for idx, item in enumerate(ordered):
                if item is None:  # pragma: no cover
                    raise RuntimeError(f"missing evaluation result for task index {idx}")
                collected.append(item)
            results = tuple(collected)

        return EvalReport(
            created_at=self._clock(),
            suite_name=self._suite_name,
            results=results,
        )
