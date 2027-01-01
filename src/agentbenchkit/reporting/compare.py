"""Baseline vs candidate evaluation report regression comparator."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from agentbenchkit.contracts.models import EvalReport, EvalResult

__all__ = [
    "ReportDiff",
    "compare_reports",
    "format_diff_markdown",
]

_COUNT_DELTA_KEYS: Final[tuple[str, ...]] = ("total", "passed", "failed", "errors", "timeouts")
_FLOAT_TOLERANCE: Final[float] = 1e-12


def _require_report(value: object, name: str) -> EvalReport:
    if not isinstance(value, EvalReport):
        raise TypeError(f"{name} must be an EvalReport, got {type(value).__name__}")
    return value


def _require_finite_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return result + 0.0


def _validate_unit_threshold(value: object, name: str) -> float:
    result = _require_finite_number(value, name)
    if result < 0.0 or result > 1.0:
        raise ValueError(f"{name} must be between 0.0 and 1.0, got {value!r}")
    return result


def _validate_optional_pct_threshold(value: object, name: str) -> float | None:
    if value is None:
        return None
    result = _require_finite_number(value, name)
    if result < 0.0:
        raise ValueError(f"{name} must be non-negative, got {value!r}")
    return result


def _index_results(report: EvalReport, label: str) -> dict[str, EvalResult]:
    indexed: dict[str, EvalResult] = {}
    for result in report.results:
        if result.task_id in indexed:
            raise ValueError(f"{label} report contains duplicate task_id: {result.task_id!r}")
        indexed[result.task_id] = result
    return indexed


def _compute_mean_increase_pct(
    baseline_values: list[float],
    candidate_values: list[float],
) -> float | None:
    if not baseline_values or not candidate_values:
        return None
    baseline_avg = sum(baseline_values) / len(baseline_values)
    if baseline_avg <= 0.0:
        return None
    candidate_avg = sum(candidate_values) / len(candidate_values)
    return (((candidate_avg - baseline_avg) / baseline_avg) * 100.0) + 0.0


def _exceeds_threshold(value: float, threshold: float) -> bool:
    return value > threshold and not math.isclose(
        value,
        threshold,
        rel_tol=0.0,
        abs_tol=_FLOAT_TOLERANCE,
    )


def _format_signed_int(value: int) -> str:
    return f"{value:+d}" if value != 0 else "0"


def _format_pct_change(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value + 0.0:+.2f}%"


def _append_task_section(lines: list[str], heading: str, task_ids: tuple[str, ...]) -> None:
    if not task_ids:
        return
    lines.append("")
    lines.append(f"### {heading}")
    for task_id in task_ids:
        lines.append(f"- `{task_id}`")


@dataclass(frozen=True, slots=True)
class ReportDiff:
    """Immutable comparison result between a baseline and candidate ``EvalReport``."""

    baseline_pass_rate: float
    candidate_pass_rate: float
    pass_rate_delta: float
    count_deltas: Mapping[str, int]
    newly_failing: tuple[str, ...]
    newly_passing: tuple[str, ...]
    added_tasks: tuple[str, ...]
    removed_tasks: tuple[str, ...]
    latency_increase_pct: float | None
    token_increase_pct: float | None
    reasons: tuple[str, ...]
    has_regression: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "baseline_pass_rate",
            _require_finite_number(self.baseline_pass_rate, "baseline_pass_rate"),
        )
        object.__setattr__(
            self,
            "candidate_pass_rate",
            _require_finite_number(self.candidate_pass_rate, "candidate_pass_rate"),
        )
        object.__setattr__(
            self,
            "pass_rate_delta",
            _require_finite_number(self.pass_rate_delta, "pass_rate_delta"),
        )
        if not isinstance(self.count_deltas, Mapping):
            raise TypeError(
                f"count_deltas must be a mapping, got {type(self.count_deltas).__name__}"
            )
        frozen_deltas: dict[str, int] = {}
        for key in _COUNT_DELTA_KEYS:
            if key not in self.count_deltas:
                raise ValueError(f"count_deltas missing required key: {key!r}")
            raw = self.count_deltas[key]
            if isinstance(raw, bool) or not isinstance(raw, int):
                raise TypeError(f"count_deltas[{key!r}] must be an int, got {type(raw).__name__}")
            frozen_deltas[key] = raw
        extra_keys = set(self.count_deltas) - set(_COUNT_DELTA_KEYS)
        if extra_keys:
            extras = ", ".join(sorted(repr(k) for k in extra_keys))
            raise ValueError(f"count_deltas contains unexpected keys: {extras}")
        object.__setattr__(self, "count_deltas", MappingProxyType(frozen_deltas))
        object.__setattr__(self, "newly_failing", tuple(self.newly_failing))
        object.__setattr__(self, "newly_passing", tuple(self.newly_passing))
        object.__setattr__(self, "added_tasks", tuple(self.added_tasks))
        object.__setattr__(self, "removed_tasks", tuple(self.removed_tasks))
        if self.latency_increase_pct is not None:
            object.__setattr__(
                self,
                "latency_increase_pct",
                _require_finite_number(self.latency_increase_pct, "latency_increase_pct"),
            )
        if self.token_increase_pct is not None:
            object.__setattr__(
                self,
                "token_increase_pct",
                _require_finite_number(self.token_increase_pct, "token_increase_pct"),
            )
        object.__setattr__(self, "reasons", tuple(self.reasons))
        if not isinstance(self.has_regression, bool):
            raise TypeError(
                f"has_regression must be a bool, got {type(self.has_regression).__name__}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Return a deterministic JSON-serializable representation."""
        return {
            "has_regression": self.has_regression,
            "baseline_pass_rate": self.baseline_pass_rate,
            "candidate_pass_rate": self.candidate_pass_rate,
            "pass_rate_delta": self.pass_rate_delta,
            "count_deltas": {key: self.count_deltas[key] for key in _COUNT_DELTA_KEYS},
            "newly_failing": list(self.newly_failing),
            "newly_passing": list(self.newly_passing),
            "added_tasks": list(self.added_tasks),
            "removed_tasks": list(self.removed_tasks),
            "latency_increase_pct": self.latency_increase_pct,
            "token_increase_pct": self.token_increase_pct,
            "reasons": list(self.reasons),
        }


def compare_reports(
    baseline: EvalReport,
    candidate: EvalReport,
    *,
    max_pass_rate_drop: float = 0.0,
    max_latency_increase_pct: float | None = None,
    max_token_increase_pct: float | None = None,
) -> ReportDiff:
    """Compare a candidate ``EvalReport`` against a baseline and detect regressions.

    A regression is flagged when any previously passing task fails/errors/times out
    in the candidate report (catching hidden swap regressions even when aggregate
    pass rate is unchanged), when the aggregate pass rate drops by more than
    ``max_pass_rate_drop``, or when average latency or total token usage increases
    beyond the configured percentage threshold.
    """
    base = _require_report(baseline, "baseline")
    cand = _require_report(candidate, "candidate")
    drop_limit = _validate_unit_threshold(max_pass_rate_drop, "max_pass_rate_drop")
    latency_limit = _validate_optional_pct_threshold(
        max_latency_increase_pct,
        "max_latency_increase_pct",
    )
    token_limit = _validate_optional_pct_threshold(
        max_token_increase_pct,
        "max_token_increase_pct",
    )

    baseline_by_id = _index_results(base, "baseline")
    candidate_by_id = _index_results(cand, "candidate")

    baseline_ids = set(baseline_by_id)
    candidate_ids = set(candidate_by_id)

    shared_ids = sorted(baseline_ids & candidate_ids)
    added_tasks = tuple(sorted(candidate_ids - baseline_ids))
    removed_tasks = tuple(sorted(baseline_ids - candidate_ids))

    newly_failing_list: list[str] = []
    newly_passing_list: list[str] = []
    for task_id in shared_ids:
        base_passed = baseline_by_id[task_id].passed
        cand_passed = candidate_by_id[task_id].passed
        if base_passed and not cand_passed:
            newly_failing_list.append(task_id)
        elif not base_passed and cand_passed:
            newly_passing_list.append(task_id)

    newly_failing = tuple(newly_failing_list)
    newly_passing = tuple(newly_passing_list)

    baseline_pass_rate = base.pass_rate + 0.0
    candidate_pass_rate = cand.pass_rate + 0.0
    pass_rate_delta = (candidate_pass_rate - baseline_pass_rate) + 0.0

    count_deltas: dict[str, int] = {
        "total": cand.total - base.total,
        "passed": cand.passed - base.passed,
        "failed": cand.failed - base.failed,
        "errors": cand.errors - base.errors,
        "timeouts": cand.timeouts - base.timeouts,
    }

    latency_increase_pct = _compute_mean_increase_pct(
        [r.duration_ms for r in base.results if r.duration_ms is not None],
        [r.duration_ms for r in cand.results if r.duration_ms is not None],
    )
    token_increase_pct = _compute_mean_increase_pct(
        [float(r.total_tokens) for r in base.results if r.total_tokens is not None],
        [float(r.total_tokens) for r in cand.results if r.total_tokens is not None],
    )

    reasons: list[str] = []
    if newly_failing:
        reasons.append(f"{len(newly_failing)} newly failing task(s): {', '.join(newly_failing)}")

    pass_rate_drop = (-pass_rate_delta) + 0.0
    if _exceeds_threshold(pass_rate_drop, drop_limit):
        reasons.append(
            f"pass rate dropped by {pass_rate_drop:.4f} "
            f"(from {baseline_pass_rate:.4f} to {candidate_pass_rate:.4f}; "
            f"max allowed drop: {drop_limit:.4f})"
        )

    if (
        latency_limit is not None
        and latency_increase_pct is not None
        and _exceeds_threshold(latency_increase_pct, latency_limit)
    ):
        reasons.append(
            f"average latency increased by {latency_increase_pct:.2f}% "
            f"(max allowed: {latency_limit:.2f}%)"
        )

    if (
        token_limit is not None
        and token_increase_pct is not None
        and _exceeds_threshold(token_increase_pct, token_limit)
    ):
        reasons.append(
            f"average total tokens increased by {token_increase_pct:.2f}% "
            f"(max allowed: {token_limit:.2f}%)"
        )

    return ReportDiff(
        baseline_pass_rate=baseline_pass_rate,
        candidate_pass_rate=candidate_pass_rate,
        pass_rate_delta=pass_rate_delta,
        count_deltas=count_deltas,
        newly_failing=newly_failing,
        newly_passing=newly_passing,
        added_tasks=added_tasks,
        removed_tasks=removed_tasks,
        latency_increase_pct=latency_increase_pct,
        token_increase_pct=token_increase_pct,
        reasons=tuple(reasons),
        has_regression=bool(reasons),
    )


def format_diff_markdown(diff: ReportDiff) -> str:
    """Format a ``ReportDiff`` as a concise, deterministic Markdown summary."""
    if not isinstance(diff, ReportDiff):
        raise TypeError(f"diff must be a ReportDiff, got {type(diff).__name__}")

    status = "REGRESSION" if diff.has_regression else "PASS"
    lines = [
        "## Report Comparison",
        "",
        f"**Status:** {status}",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        (
            f"| Pass Rate | {diff.baseline_pass_rate:.2%} -> {diff.candidate_pass_rate:.2%} "
            f"({diff.pass_rate_delta * 100.0 + 0.0:+.2f} pp) |"
        ),
        f"| Total Delta | {_format_signed_int(diff.count_deltas['total'])} |",
        f"| Passed Delta | {_format_signed_int(diff.count_deltas['passed'])} |",
        f"| Failed Delta | {_format_signed_int(diff.count_deltas['failed'])} |",
        f"| Errors Delta | {_format_signed_int(diff.count_deltas['errors'])} |",
        f"| Timeouts Delta | {_format_signed_int(diff.count_deltas['timeouts'])} |",
        f"| Avg Latency Change | {_format_pct_change(diff.latency_increase_pct)} |",
        f"| Avg Token Change | {_format_pct_change(diff.token_increase_pct)} |",
    ]

    if diff.reasons:
        lines.append("")
        lines.append("### Regression Reasons")
        for reason in diff.reasons:
            lines.append(f"- {reason}")

    _append_task_section(lines, "Newly Failing Tasks", diff.newly_failing)
    _append_task_section(lines, "Newly Passing Tasks", diff.newly_passing)
    _append_task_section(lines, "Added Tasks", diff.added_tasks)
    _append_task_section(lines, "Removed Tasks", diff.removed_tasks)

    return "\n".join(lines) + "\n"
