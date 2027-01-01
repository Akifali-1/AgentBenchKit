"""Unit tests for offline latency, token, and cost estimation metrics."""

from __future__ import annotations

import json
import math
from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from agentbenchkit.contracts.models import EvalReport, EvalResult
from agentbenchkit.reporting.metrics import (
    CostEstimate,
    LatencySummary,
    ModelPricing,
    TokenSummary,
    estimate_cost,
    summarize_latency,
    summarize_tokens,
)


def _make_report(*results: EvalResult) -> EvalReport:
    return EvalReport(
        created_at="2027-01-01T00:00:00Z",
        suite_name="metrics-test",
        results=results,
    )


def _make_result(
    task_id: str,
    *,
    duration_ms: float | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> EvalResult:
    return EvalResult(
        task_id=task_id,
        status="completed",
        duration_ms=duration_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def test_latency_empty_report() -> None:
    summary = summarize_latency(_make_report())
    assert summary == LatencySummary(
        count=0,
        missing_tasks=0,
        min_ms=None,
        mean_ms=None,
        p50_ms=None,
        p95_ms=None,
        max_ms=None,
    )


def test_latency_all_missing() -> None:
    report = _make_report(_make_result("t1"), _make_result("t2"))
    summary = summarize_latency(report)
    assert summary.count == 0
    assert summary.missing_tasks == 2
    assert summary.min_ms is None
    assert summary.mean_ms is None
    assert summary.p50_ms is None
    assert summary.p95_ms is None
    assert summary.max_ms is None


def test_latency_single_task() -> None:
    report = _make_report(_make_result("t1", duration_ms=42.5))
    summary = summarize_latency(report)
    assert summary == LatencySummary(
        count=1,
        missing_tasks=0,
        min_ms=42.5,
        mean_ms=42.5,
        p50_ms=42.5,
        p95_ms=42.5,
        max_ms=42.5,
    )


def test_latency_odd_count_linear_interpolation() -> None:
    # Sorted: [10, 20, 30, 40, 100] (n=5)
    # p50: pos = 0.50 * 4 = 2.0 -> 30.0
    # p95: pos = 0.95 * 4 = 3.8 -> 40 * 0.2 + 100 * 0.8 = 88.0
    report = _make_report(
        _make_result("t1", duration_ms=100.0),
        _make_result("t2", duration_ms=10.0),
        _make_result("t3", duration_ms=40.0),
        _make_result("t4", duration_ms=20.0),
        _make_result("t5", duration_ms=30.0),
    )
    summary = summarize_latency(report)
    assert summary.count == 5
    assert summary.missing_tasks == 0
    assert summary.min_ms == 10.0
    assert summary.mean_ms == pytest.approx(40.0)
    assert summary.p50_ms == pytest.approx(30.0)
    assert summary.p95_ms == pytest.approx(88.0)
    assert summary.max_ms == 100.0


def test_latency_even_count_and_partial_missing() -> None:
    # Sorted observed: [10, 20, 30, 40] (n=4), 2 missing
    # p50: pos = 0.50 * 3 = 1.5 -> 20 * 0.5 + 30 * 0.5 = 25.0
    # p95: pos = 0.95 * 3 = 2.85 -> 30 * 0.15 + 40 * 0.85 = 38.5
    report = _make_report(
        _make_result("t1", duration_ms=40.0),
        _make_result("t2", duration_ms=None),
        _make_result("t3", duration_ms=10.0),
        _make_result("t4", duration_ms=30.0),
        _make_result("t5", duration_ms=None),
        _make_result("t6", duration_ms=20.0),
    )
    summary = summarize_latency(report)
    assert summary.count == 4
    assert summary.missing_tasks == 2
    assert summary.min_ms == 10.0
    assert summary.mean_ms == pytest.approx(25.0)
    assert summary.p50_ms == pytest.approx(25.0)
    assert summary.p95_ms == pytest.approx(38.5)
    assert summary.max_ms == 40.0


def test_tokens_empty_and_all_missing_preserve_none() -> None:
    assert summarize_tokens(_make_report()) == TokenSummary(
        prompt_tokens=None,
        completion_tokens=None,
        total_tokens=None,
        observed_tasks=0,
        missing_tasks=0,
    )
    partial_only = _make_report(
        _make_result("t1", prompt_tokens=100, completion_tokens=None),
        _make_result("t2", prompt_tokens=None, completion_tokens=50),
        _make_result("t3"),
    )
    assert summarize_tokens(partial_only) == TokenSummary(
        prompt_tokens=None,
        completion_tokens=None,
        total_tokens=None,
        observed_tasks=0,
        missing_tasks=3,
    )


def test_tokens_partial_missing_excludes_incomplete_tasks() -> None:
    report = _make_report(
        _make_result("t1", prompt_tokens=100, completion_tokens=25),
        _make_result("t2", prompt_tokens=500, completion_tokens=None),
        _make_result("t3", prompt_tokens=None, completion_tokens=300),
        _make_result("t4", prompt_tokens=0, completion_tokens=0),
    )
    summary = summarize_tokens(report)
    assert summary == TokenSummary(
        prompt_tokens=100,
        completion_tokens=25,
        total_tokens=125,
        observed_tasks=2,
        missing_tasks=2,
    )


def test_estimate_cost_returns_none_when_no_complete_tokens() -> None:
    pricing = ModelPricing(
        model_name="example-model",
        prompt_per_million=2.5,
        completion_per_million=10.0,
    )
    assert estimate_cost(_make_report(), pricing) is None
    report = _make_report(
        _make_result("t1", prompt_tokens=1000, completion_tokens=None),
        _make_result("t2", prompt_tokens=None, completion_tokens=200),
    )
    assert estimate_cost(report, pricing) is None


def test_estimate_cost_valid_math_and_missing_tasks() -> None:
    pricing = ModelPricing(
        model_name="example-model",
        prompt_per_million=2.0,
        completion_per_million=8.0,
        currency="EUR",
    )
    report = _make_report(
        _make_result("t1", prompt_tokens=500_000, completion_tokens=250_000),
        _make_result("t2", prompt_tokens=250_000, completion_tokens=125_000),
        _make_result("t3", prompt_tokens=999_999, completion_tokens=None),
    )
    estimate = estimate_cost(report, pricing)
    assert estimate is not None
    assert estimate.model_name == "example-model"
    assert estimate.currency == "EUR"
    assert estimate.prompt_cost == pytest.approx(1.5)
    assert estimate.completion_cost == pytest.approx(3.0)
    assert estimate.total_cost == pytest.approx(4.5)
    assert estimate.observed_tasks == 2
    assert estimate.missing_tasks == 1


def test_estimate_cost_zero_observed_tokens_is_zero_cost() -> None:
    pricing = ModelPricing(
        model_name="free-tier",
        prompt_per_million=0,
        completion_per_million=-0.0,
    )
    report = _make_report(_make_result("t1", prompt_tokens=0, completion_tokens=0))
    estimate = estimate_cost(report, pricing)
    assert estimate == CostEstimate(
        model_name="free-tier",
        currency="USD",
        prompt_cost=0.0,
        completion_cost=0.0,
        total_cost=0.0,
        observed_tasks=1,
        missing_tasks=0,
    )


@pytest.mark.parametrize(
    ("kwargs", "exc"),
    [
        ({"model_name": "", "prompt_per_million": 1.0, "completion_per_million": 1.0}, ValueError),
        (
            {"model_name": "m", "prompt_per_million": -0.1, "completion_per_million": 1.0},
            ValueError,
        ),
        (
            {"model_name": "m", "prompt_per_million": 1.0, "completion_per_million": -1.0},
            ValueError,
        ),
        (
            {"model_name": "m", "prompt_per_million": math.nan, "completion_per_million": 1.0},
            ValueError,
        ),
        (
            {"model_name": "m", "prompt_per_million": 1.0, "completion_per_million": math.inf},
            ValueError,
        ),
        (
            {"model_name": "m", "prompt_per_million": -math.inf, "completion_per_million": 1.0},
            ValueError,
        ),
        ({"model_name": "m", "prompt_per_million": True, "completion_per_million": 1.0}, TypeError),
        (
            {"model_name": "m", "prompt_per_million": 1.0, "completion_per_million": False},
            TypeError,
        ),
        (
            {"model_name": "m", "prompt_per_million": "1.0", "completion_per_million": 1.0},
            TypeError,
        ),
        (
            {
                "model_name": "m",
                "prompt_per_million": 1.0,
                "completion_per_million": 1.0,
                "currency": "   ",
            },
            ValueError,
        ),
    ],
)
def test_model_pricing_validation(kwargs: dict[str, Any], exc: type[Exception]) -> None:
    with pytest.raises(exc):
        ModelPricing(**kwargs)


def test_dataclasses_are_frozen() -> None:
    pricing = ModelPricing(
        model_name="m",
        prompt_per_million=1.0,
        completion_per_million=2.0,
    )
    latency = summarize_latency(_make_report(_make_result("t1", duration_ms=5.0)))
    tokens = summarize_tokens(
        _make_report(_make_result("t1", prompt_tokens=1, completion_tokens=2))
    )
    cost = estimate_cost(
        _make_report(_make_result("t1", prompt_tokens=1, completion_tokens=2)),
        pricing,
    )
    assert cost is not None

    with pytest.raises(FrozenInstanceError):
        pricing.prompt_per_million = 9.0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        latency.count = 9  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        tokens.observed_tasks = 9  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        cost.total_cost = 9.0  # type: ignore[misc]


def test_to_dict_json_roundtrip() -> None:
    report = _make_report(
        _make_result("t1", duration_ms=10.0, prompt_tokens=1_000, completion_tokens=500),
        _make_result("t2", duration_ms=30.0, prompt_tokens=None, completion_tokens=200),
    )
    pricing = ModelPricing(
        model_name="example-model",
        prompt_per_million=1.5,
        completion_per_million=6.0,
    )
    latency = summarize_latency(report)
    tokens = summarize_tokens(report)
    cost = estimate_cost(report, pricing)
    assert cost is not None

    for obj in (latency, tokens, cost):
        payload = obj.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    empty_latency = summarize_latency(_make_report())
    empty_tokens = summarize_tokens(_make_report())
    for obj in (empty_latency, empty_tokens):
        payload = obj.to_dict()
        assert json.loads(json.dumps(payload)) == payload


def test_input_type_checks() -> None:
    pricing = ModelPricing(
        model_name="example-model",
        prompt_per_million=1.0,
        completion_per_million=1.0,
    )
    with pytest.raises(TypeError):
        summarize_latency("not-a-report")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        summarize_tokens("not-a-report")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        estimate_cost("not-a-report", pricing)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        estimate_cost(_make_report(), "not-pricing")  # type: ignore[arg-type]
