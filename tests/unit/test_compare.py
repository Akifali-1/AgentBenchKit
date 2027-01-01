"""Unit tests for baseline vs candidate report regression comparator."""

from __future__ import annotations

import json
import math
from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from agentbenchkit.contracts.models import AssertionResult, EvalReport, EvalResult, RunStatus
from agentbenchkit.reporting.compare import ReportDiff, compare_reports, format_diff_markdown


def _make_result(
    task_id: str,
    *,
    status: RunStatus = "completed",
    passed: bool | None = None,
    duration_ms: float | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> EvalResult:
    assertions: tuple[AssertionResult, ...] = ()
    if passed is not None:
        assertions = (AssertionResult(name="check", passed=passed),)
    return EvalResult(
        task_id=task_id,
        status=status,
        assertions=assertions,
        duration_ms=duration_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def _make_report(
    results: tuple[EvalResult, ...],
    *,
    suite_name: str = "suite",
    created_at: str = "2026-01-01T00:00:00Z",
) -> EvalReport:
    return EvalReport(created_at=created_at, suite_name=suite_name, results=results)


def test_unchanged_reports_have_no_regression() -> None:
    results = (
        _make_result(
            "t1", status="completed", duration_ms=100.0, prompt_tokens=10, completion_tokens=20
        ),
        _make_result(
            "t2", status="failed", duration_ms=200.0, prompt_tokens=30, completion_tokens=40
        ),
    )
    diff = compare_reports(_make_report(results), _make_report(results))

    assert isinstance(diff, ReportDiff)
    assert diff.has_regression is False
    assert diff.baseline_pass_rate == pytest.approx(0.5)
    assert diff.candidate_pass_rate == pytest.approx(0.5)
    assert diff.pass_rate_delta == pytest.approx(0.0)
    assert not math.copysign(1.0, diff.pass_rate_delta) < 0.0
    assert dict(diff.count_deltas) == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "errors": 0,
        "timeouts": 0,
    }
    assert diff.newly_failing == ()
    assert diff.newly_passing == ()
    assert diff.added_tasks == ()
    assert diff.removed_tasks == ()
    assert diff.latency_increase_pct == pytest.approx(0.0)
    assert diff.token_increase_pct == pytest.approx(0.0)
    assert diff.reasons == ()


def test_improved_report_has_no_regression() -> None:
    baseline = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=200.0, prompt_tokens=100, completion_tokens=50
            ),
            _make_result(
                "t2", status="failed", duration_ms=200.0, prompt_tokens=100, completion_tokens=50
            ),
            _make_result(
                "t3", status="error", duration_ms=200.0, prompt_tokens=100, completion_tokens=50
            ),
        )
    )
    candidate = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=100.0, prompt_tokens=50, completion_tokens=25
            ),
            _make_result(
                "t2", status="completed", duration_ms=100.0, prompt_tokens=50, completion_tokens=25
            ),
            _make_result(
                "t3", status="completed", duration_ms=100.0, prompt_tokens=50, completion_tokens=25
            ),
        )
    )

    diff = compare_reports(
        baseline,
        candidate,
        max_latency_increase_pct=5.0,
        max_token_increase_pct=5.0,
    )

    assert diff.has_regression is False
    assert diff.newly_passing == ("t2", "t3")
    assert diff.newly_failing == ()
    assert diff.pass_rate_delta == pytest.approx(2.0 / 3.0)
    assert dict(diff.count_deltas) == {
        "total": 0,
        "passed": 2,
        "failed": -1,
        "errors": -1,
        "timeouts": 0,
    }
    assert diff.latency_increase_pct == pytest.approx(-50.0)
    assert diff.token_increase_pct == pytest.approx(-50.0)
    assert diff.reasons == ()


def test_pass_rate_drop_and_threshold_boundary() -> None:
    baseline = _make_report(tuple(_make_result(f"t{i}", status="completed") for i in range(10)))
    # Add 2 failing tasks so aggregate pass rate drops without flipping any shared task.
    candidate = _make_report(
        (
            *(_make_result(f"t{i}", status="completed") for i in range(10)),
            _make_result("t10", status="failed"),
            _make_result("t11", status="failed"),
        )
    )
    # pass rate: 1.0 -> 10/12 (0.8333...), drop = 1/6 ~= 0.1667
    strict_diff = compare_reports(baseline, candidate, max_pass_rate_drop=0.1)
    assert strict_diff.has_regression is True
    assert strict_diff.newly_failing == ()
    assert strict_diff.added_tasks == ("t10", "t11")
    assert len(strict_diff.reasons) == 1
    assert "pass rate dropped" in strict_diff.reasons[0]

    tolerant_diff = compare_reports(baseline, candidate, max_pass_rate_drop=0.2)
    assert tolerant_diff.has_regression is False
    assert tolerant_diff.reasons == ()


def test_pass_rate_drop_float_boundary_is_not_flaky() -> None:
    # 7/10 -> 6/10 has exact drop 0.1, though IEEE-754 gives 0.6 - 0.7 = -0.10000000000000009.
    baseline = _make_report(
        tuple(_make_result(f"t{i}", status="completed") for i in range(7))
        + tuple(_make_result(f"f{i}", status="failed") for i in range(3))
    )
    candidate = _make_report(
        tuple(_make_result(f"t{i}", status="completed") for i in range(6))
        + tuple(_make_result(f"f{i}", status="failed") for i in range(4))
    )

    diff = compare_reports(baseline, candidate, max_pass_rate_drop=0.1)
    assert diff.has_regression is False
    assert diff.reasons == ()


def test_hidden_swap_regression_detected_with_same_pass_rate() -> None:
    baseline = _make_report(
        (
            _make_result("t1", status="completed", passed=True),
            _make_result("t2", status="failed"),
            _make_result("t3", status="completed", passed=True),
            _make_result("t4", status="timeout"),
        )
    )
    candidate = _make_report(
        (
            _make_result("t1", status="completed", passed=False),
            _make_result("t2", status="completed", passed=True),
            _make_result("t3", status="error"),
            _make_result("t4", status="completed", passed=True),
        )
    )

    diff = compare_reports(baseline, candidate, max_pass_rate_drop=1.0)

    assert diff.baseline_pass_rate == pytest.approx(0.5)
    assert diff.candidate_pass_rate == pytest.approx(0.5)
    assert diff.pass_rate_delta == pytest.approx(0.0)
    assert diff.newly_failing == ("t1", "t3")
    assert diff.newly_passing == ("t2", "t4")
    assert diff.has_regression is True
    assert len(diff.reasons) == 1
    assert "t1, t3" in diff.reasons[0]


def test_added_and_removed_tasks_are_sorted() -> None:
    baseline = _make_report(
        (
            _make_result("z_removed", status="completed"),
            _make_result("a_removed", status="failed"),
            _make_result("shared", status="completed"),
        )
    )
    candidate = _make_report(
        (
            _make_result("shared", status="completed"),
            _make_result("z_added", status="completed"),
            _make_result("a_added", status="timeout"),
        )
    )

    diff = compare_reports(baseline, candidate)

    assert diff.added_tasks == ("a_added", "z_added")
    assert diff.removed_tasks == ("a_removed", "z_removed")
    assert dict(diff.count_deltas) == {
        "total": 0,
        "passed": 0,
        "failed": -1,
        "errors": 0,
        "timeouts": 1,
    }
    assert diff.has_regression is False


def test_empty_reports_and_missing_telemetry() -> None:
    empty_diff = compare_reports(_make_report(()), _make_report(()))
    assert empty_diff.has_regression is False
    assert empty_diff.baseline_pass_rate == pytest.approx(0.0)
    assert empty_diff.candidate_pass_rate == pytest.approx(0.0)
    assert empty_diff.pass_rate_delta == pytest.approx(0.0)
    assert empty_diff.latency_increase_pct is None
    assert empty_diff.token_increase_pct is None

    no_telemetry_base = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=0.0, prompt_tokens=0, completion_tokens=0
            ),
        )
    )
    no_telemetry_cand = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=100.0, prompt_tokens=10, completion_tokens=10
            ),
        )
    )
    zero_base_diff = compare_reports(
        no_telemetry_base,
        no_telemetry_cand,
        max_latency_increase_pct=0.0,
        max_token_increase_pct=0.0,
    )
    assert zero_base_diff.latency_increase_pct is None
    assert zero_base_diff.token_increase_pct is None
    assert zero_base_diff.has_regression is False

    partial_base = _make_report(
        (_make_result("t1", status="completed", prompt_tokens=10, completion_tokens=None),)
    )
    partial_cand = _make_report(
        (_make_result("t1", status="completed", prompt_tokens=20, completion_tokens=30),)
    )
    partial_diff = compare_reports(partial_base, partial_cand, max_token_increase_pct=0.0)
    assert partial_diff.token_increase_pct is None
    assert partial_diff.has_regression is False


def test_latency_and_token_thresholds() -> None:
    baseline = _make_report(
        (
            _make_result("t1", duration_ms=100.0, prompt_tokens=60, completion_tokens=40),
            _make_result("t2", duration_ms=300.0, prompt_tokens=100, completion_tokens=100),
        )
    )
    # baseline avg latency = 200.0, avg tokens = 150.0
    candidate = _make_report(
        (
            _make_result("t1", duration_ms=120.0, prompt_tokens=72, completion_tokens=48),
            _make_result("t2", duration_ms=360.0, prompt_tokens=120, completion_tokens=120),
        )
    )
    # candidate avg latency = 240.0 (+20%), avg tokens = 180.0 (+20%)

    exact_diff = compare_reports(
        baseline,
        candidate,
        max_latency_increase_pct=20.0,
        max_token_increase_pct=20.0,
    )
    assert exact_diff.latency_increase_pct == pytest.approx(20.0)
    assert exact_diff.token_increase_pct == pytest.approx(20.0)
    assert exact_diff.has_regression is False

    exceeded_diff = compare_reports(
        baseline,
        candidate,
        max_latency_increase_pct=19.9,
        max_token_increase_pct=10.0,
    )
    assert exceeded_diff.has_regression is True
    assert len(exceeded_diff.reasons) == 2
    assert "average latency increased by 20.00%" in exceeded_diff.reasons[0]
    assert "average total tokens increased by 20.00%" in exceeded_diff.reasons[1]

    # Without thresholds, resource increases do not flag a regression.
    no_limit_diff = compare_reports(baseline, candidate)
    assert no_limit_diff.latency_increase_pct == pytest.approx(20.0)
    assert no_limit_diff.token_increase_pct == pytest.approx(20.0)
    assert no_limit_diff.has_regression is False


def test_duplicate_task_ids_raise_value_error() -> None:
    dup = _make_report(
        (
            _make_result("t1", status="completed"),
            _make_result("t1", status="failed"),
        )
    )
    ok = _make_report((_make_result("t1", status="completed"),))

    with pytest.raises(ValueError, match="baseline report contains duplicate task_id: 't1'"):
        compare_reports(dup, ok)

    with pytest.raises(ValueError, match="candidate report contains duplicate task_id: 't1'"):
        compare_reports(ok, dup)


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"max_pass_rate_drop": -0.01}, ValueError),
        ({"max_pass_rate_drop": 1.01}, ValueError),
        ({"max_pass_rate_drop": float("nan")}, ValueError),
        ({"max_pass_rate_drop": float("inf")}, ValueError),
        ({"max_pass_rate_drop": True}, TypeError),
        ({"max_latency_increase_pct": -1.0}, ValueError),
        ({"max_latency_increase_pct": float("nan")}, ValueError),
        ({"max_latency_increase_pct": float("inf")}, ValueError),
        ({"max_latency_increase_pct": False}, TypeError),
        ({"max_token_increase_pct": -0.1}, ValueError),
        ({"max_token_increase_pct": float("-inf")}, ValueError),
        ({"max_token_increase_pct": "10"}, TypeError),
    ],
)
def test_invalid_thresholds_raise(kwargs: dict[str, Any], exc_type: type[Exception]) -> None:
    report = _make_report((_make_result("t1"),))
    with pytest.raises(exc_type):
        compare_reports(report, report, **kwargs)


def test_invalid_report_inputs_raise_type_error() -> None:
    report = _make_report((_make_result("t1"),))
    with pytest.raises(TypeError, match="baseline must be an EvalReport"):
        compare_reports({}, report)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="candidate must be an EvalReport"):
        compare_reports(report, None)  # type: ignore[arg-type]


def test_report_diff_is_immutable_and_json_roundtrips() -> None:
    baseline = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=100.0, prompt_tokens=10, completion_tokens=10
            ),
            _make_result(
                "t2", status="failed", duration_ms=100.0, prompt_tokens=10, completion_tokens=10
            ),
        )
    )
    candidate = _make_report(
        (
            _make_result(
                "t1", status="failed", duration_ms=150.0, prompt_tokens=15, completion_tokens=15
            ),
            _make_result(
                "t3", status="completed", duration_ms=150.0, prompt_tokens=15, completion_tokens=15
            ),
        )
    )

    diff = compare_reports(baseline, candidate)

    with pytest.raises(FrozenInstanceError):
        diff.has_regression = False  # type: ignore[misc]
    with pytest.raises(TypeError):
        diff.count_deltas["total"] = 99  # type: ignore[index]

    payload = diff.to_dict()
    encoded = json.dumps(payload, sort_keys=True)
    decoded = json.loads(encoded)
    assert decoded == payload
    assert decoded == {
        "has_regression": True,
        "baseline_pass_rate": 0.5,
        "candidate_pass_rate": 0.5,
        "pass_rate_delta": 0.0,
        "count_deltas": {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "timeouts": 0,
        },
        "newly_failing": ["t1"],
        "newly_passing": [],
        "added_tasks": ["t3"],
        "removed_tasks": ["t2"],
        "latency_increase_pct": 50.0,
        "token_increase_pct": 50.0,
        "reasons": ["1 newly failing task(s): t1"],
    }


def test_format_diff_markdown_regression_and_pass() -> None:
    baseline = _make_report(
        (
            _make_result(
                "t1", status="completed", duration_ms=100.0, prompt_tokens=10, completion_tokens=10
            ),
            _make_result(
                "t2", status="failed", duration_ms=100.0, prompt_tokens=10, completion_tokens=10
            ),
        )
    )
    candidate = _make_report(
        (
            _make_result(
                "t1", status="error", duration_ms=125.0, prompt_tokens=12, completion_tokens=13
            ),
            _make_result(
                "t2", status="completed", duration_ms=125.0, prompt_tokens=12, completion_tokens=13
            ),
            _make_result(
                "t3", status="completed", duration_ms=125.0, prompt_tokens=12, completion_tokens=13
            ),
        )
    )

    reg_diff = compare_reports(baseline, candidate, max_token_increase_pct=10.0)
    md = format_diff_markdown(reg_diff)
    assert "## Report Comparison" in md
    assert "**Status:** REGRESSION" in md
    assert "+25.00%" in md
    assert "### Regression Reasons" in md
    assert "### Newly Failing Tasks" in md
    assert "- `t1`" in md
    assert "### Newly Passing Tasks" in md
    assert "- `t2`" in md
    assert "### Added Tasks" in md
    assert "- `t3`" in md

    pass_diff = compare_reports(baseline, baseline)
    pass_md = format_diff_markdown(pass_diff)
    assert "**Status:** PASS" in pass_md
    assert "### Regression Reasons" not in pass_md
    assert "### Newly Failing Tasks" not in pass_md
    assert "### Newly Passing Tasks" not in pass_md
    assert "### Added Tasks" not in pass_md
    assert "### Removed Tasks" not in pass_md
