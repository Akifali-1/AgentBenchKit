"""Offline latency, token accounting, and cost estimation metrics for evaluation reports."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Final

from agentbenchkit.contracts.models import EvalReport

__all__ = [
    "CostEstimate",
    "LatencySummary",
    "ModelPricing",
    "TokenSummary",
    "estimate_cost",
    "summarize_latency",
    "summarize_tokens",
]

_TOKENS_PER_MILLION: Final[float] = 1_000_000.0


def _require_eval_report(value: object) -> EvalReport:
    if not isinstance(value, EvalReport):
        raise TypeError(f"report must be an EvalReport, got {type(value).__name__}")
    return value


def _require_non_empty_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return value


def _require_non_negative_finite_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    if result < 0.0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return result + 0.0


def _linear_percentile(sorted_values: list[float], quantile: float) -> float:
    """Compute a percentile using linear interpolation between adjacent ranks.

    For a sorted non-empty sequence ``sorted_values`` of length ``n`` and a
    quantile ``q`` in ``[0.0, 1.0]``:

        pos = q * (n - 1)
        i = floor(pos)
        f = pos - i
        percentile = sorted_values[i] * (1 - f) + sorted_values[i + 1] * f

    When ``f == 0`` (including ``n == 1`` or ``q == 1.0``), ``sorted_values[i]``
    is returned directly.
    """
    n = len(sorted_values)
    pos = quantile * (n - 1)
    lower = math.floor(pos)
    fraction = pos - lower
    if fraction == 0.0:
        return sorted_values[lower]
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[lower + 1] * fraction


@dataclass(frozen=True, slots=True)
class LatencySummary:
    """Summary statistics for observed task durations in milliseconds."""

    count: int
    missing_tasks: int
    min_ms: float | None
    mean_ms: float | None
    p50_ms: float | None
    p95_ms: float | None
    max_ms: float | None

    def __post_init__(self) -> None:
        count = _require_non_negative_int(self.count, "count")
        missing_tasks = _require_non_negative_int(self.missing_tasks, "missing_tasks")
        object.__setattr__(self, "count", count)
        object.__setattr__(self, "missing_tasks", missing_tasks)
        for field_name in ("min_ms", "mean_ms", "p50_ms", "p95_ms", "max_ms"):
            raw = getattr(self, field_name)
            if count == 0:
                if raw is not None:
                    raise ValueError(f"{field_name} must be None when count is 0")
                continue
            if raw is None:
                raise ValueError(f"{field_name} must not be None when count > 0")
            object.__setattr__(
                self,
                field_name,
                _require_non_negative_finite_float(raw, field_name),
            )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "count": self.count,
            "missing_tasks": self.missing_tasks,
            "min_ms": self.min_ms,
            "mean_ms": self.mean_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "max_ms": self.max_ms,
        }


@dataclass(frozen=True, slots=True)
class TokenSummary:
    """Aggregate token usage across tasks with complete token telemetry."""

    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    observed_tasks: int
    missing_tasks: int

    def __post_init__(self) -> None:
        observed_tasks = _require_non_negative_int(self.observed_tasks, "observed_tasks")
        missing_tasks = _require_non_negative_int(self.missing_tasks, "missing_tasks")
        object.__setattr__(self, "observed_tasks", observed_tasks)
        object.__setattr__(self, "missing_tasks", missing_tasks)
        for field_name in ("prompt_tokens", "completion_tokens", "total_tokens"):
            raw = getattr(self, field_name)
            if observed_tasks == 0:
                if raw is not None:
                    raise ValueError(f"{field_name} must be None when observed_tasks is 0")
                continue
            if raw is None:
                raise ValueError(f"{field_name} must not be None when observed_tasks > 0")
            object.__setattr__(
                self,
                field_name,
                _require_non_negative_int(raw, field_name),
            )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "observed_tasks": self.observed_tasks,
            "missing_tasks": self.missing_tasks,
        }


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """Offline per-million-token pricing used for cost estimation."""

    model_name: str
    prompt_per_million: float
    completion_per_million: float
    currency: str = "USD"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "model_name",
            _require_non_empty_str(self.model_name, "model_name"),
        )
        object.__setattr__(
            self,
            "prompt_per_million",
            _require_non_negative_finite_float(self.prompt_per_million, "prompt_per_million"),
        )
        object.__setattr__(
            self,
            "completion_per_million",
            _require_non_negative_finite_float(
                self.completion_per_million,
                "completion_per_million",
            ),
        )
        object.__setattr__(
            self,
            "currency",
            _require_non_empty_str(self.currency, "currency"),
        )


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """Estimated offline token cost across tasks with complete token telemetry."""

    model_name: str
    currency: str
    prompt_cost: float
    completion_cost: float
    total_cost: float
    observed_tasks: int
    missing_tasks: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "model_name",
            _require_non_empty_str(self.model_name, "model_name"),
        )
        object.__setattr__(
            self,
            "currency",
            _require_non_empty_str(self.currency, "currency"),
        )
        object.__setattr__(
            self,
            "prompt_cost",
            _require_non_negative_finite_float(self.prompt_cost, "prompt_cost"),
        )
        object.__setattr__(
            self,
            "completion_cost",
            _require_non_negative_finite_float(self.completion_cost, "completion_cost"),
        )
        object.__setattr__(
            self,
            "total_cost",
            _require_non_negative_finite_float(self.total_cost, "total_cost"),
        )
        object.__setattr__(
            self,
            "observed_tasks",
            _require_non_negative_int(self.observed_tasks, "observed_tasks"),
        )
        object.__setattr__(
            self,
            "missing_tasks",
            _require_non_negative_int(self.missing_tasks, "missing_tasks"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "model_name": self.model_name,
            "currency": self.currency,
            "prompt_cost": self.prompt_cost,
            "completion_cost": self.completion_cost,
            "total_cost": self.total_cost,
            "observed_tasks": self.observed_tasks,
            "missing_tasks": self.missing_tasks,
        }


def summarize_latency(report: EvalReport) -> LatencySummary:
    """Summarize task duration statistics from an evaluation report.

    Uses linear-interpolation percentiles between adjacent sorted indices:
    ``pos = q * (n - 1)``, ``i = floor(pos)``, ``f = pos - i``, and
    ``percentile = sorted[i] * (1 - f) + sorted[i + 1] * f``.

    Tasks with ``duration_ms is None`` are excluded from statistics and counted
    in ``missing_tasks``.
    """
    _require_eval_report(report)
    durations = sorted(
        result.duration_ms for result in report.results if result.duration_ms is not None
    )
    count = len(durations)
    missing_tasks = len(report.results) - count
    if count == 0:
        return LatencySummary(
            count=0,
            missing_tasks=missing_tasks,
            min_ms=None,
            mean_ms=None,
            p50_ms=None,
            p95_ms=None,
            max_ms=None,
        )
    return LatencySummary(
        count=count,
        missing_tasks=missing_tasks,
        min_ms=durations[0],
        mean_ms=math.fsum(durations) / count,
        p50_ms=_linear_percentile(durations, 0.50),
        p95_ms=_linear_percentile(durations, 0.95),
        max_ms=durations[-1],
    )


def summarize_tokens(report: EvalReport) -> TokenSummary:
    """Aggregate token usage across tasks where both token counts are present.

    A task is counted as observed only when both ``prompt_tokens`` and
    ``completion_tokens`` are known (equivalently, ``result.total_tokens is not None``).
    When no tasks have complete token telemetry, all token totals are ``None``
    rather than ``0``.
    """
    _require_eval_report(report)
    prompt_total = 0
    completion_total = 0
    observed_tasks = 0
    for result in report.results:
        prompt_tokens = result.prompt_tokens
        completion_tokens = result.completion_tokens
        if result.total_tokens is None or prompt_tokens is None or completion_tokens is None:
            continue
        prompt_total += prompt_tokens
        completion_total += completion_tokens
        observed_tasks += 1

    missing_tasks = len(report.results) - observed_tasks
    if observed_tasks == 0:
        return TokenSummary(
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            observed_tasks=0,
            missing_tasks=missing_tasks,
        )
    return TokenSummary(
        prompt_tokens=prompt_total,
        completion_tokens=completion_total,
        total_tokens=prompt_total + completion_total,
        observed_tasks=observed_tasks,
        missing_tasks=missing_tasks,
    )


def estimate_cost(report: EvalReport, pricing: ModelPricing) -> CostEstimate | None:
    """Estimate token cost offline across tasks with complete token telemetry.

    Returns ``None`` when zero tasks have both ``prompt_tokens`` and
    ``completion_tokens`` recorded. Otherwise, estimates cost only across
    observed tasks and records the number of excluded tasks in ``missing_tasks``.
    """
    _require_eval_report(report)
    if not isinstance(pricing, ModelPricing):
        raise TypeError(f"pricing must be a ModelPricing, got {type(pricing).__name__}")
    summary = summarize_tokens(report)
    if (
        summary.observed_tasks == 0
        or summary.prompt_tokens is None
        or summary.completion_tokens is None
    ):
        return None
    prompt_cost = (summary.prompt_tokens / _TOKENS_PER_MILLION) * pricing.prompt_per_million
    completion_cost = (
        summary.completion_tokens / _TOKENS_PER_MILLION
    ) * pricing.completion_per_million
    total_cost = prompt_cost + completion_cost
    return CostEstimate(
        model_name=pricing.model_name,
        currency=pricing.currency,
        prompt_cost=prompt_cost,
        completion_cost=completion_cost,
        total_cost=total_cost,
        observed_tasks=summary.observed_tasks,
        missing_tasks=summary.missing_tasks,
    )
