"""Reporting, redaction, comparison, and metrics utilities for AgentBenchKit."""

from __future__ import annotations

from agentbenchkit.reporting.compare import (
    ReportDiff,
    compare_reports,
    format_diff_markdown,
)
from agentbenchkit.reporting.formatters import (
    format_report_json,
    format_report_markdown,
)
from agentbenchkit.reporting.io import (
    load_report_json,
    report_from_dict,
)
from agentbenchkit.reporting.junit import (
    format_report_junit_xml,
    write_github_step_summary,
)
from agentbenchkit.reporting.metrics import (
    CostEstimate,
    LatencySummary,
    ModelPricing,
    TokenSummary,
    estimate_cost,
    summarize_latency,
    summarize_tokens,
)
from agentbenchkit.reporting.redaction import (
    DEFAULT_REDACTION_REPLACEMENT,
    DEFAULT_SENSITIVE_KEYS,
    is_sensitive_key,
    redact_secrets,
)

__all__ = [
    "DEFAULT_REDACTION_REPLACEMENT",
    "DEFAULT_SENSITIVE_KEYS",
    "CostEstimate",
    "LatencySummary",
    "ModelPricing",
    "ReportDiff",
    "TokenSummary",
    "compare_reports",
    "estimate_cost",
    "format_diff_markdown",
    "format_report_json",
    "format_report_junit_xml",
    "format_report_markdown",
    "is_sensitive_key",
    "load_report_json",
    "redact_secrets",
    "report_from_dict",
    "summarize_latency",
    "summarize_tokens",
    "write_github_step_summary",
]
