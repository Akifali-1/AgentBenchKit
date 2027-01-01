"""Deterministic JSON and Markdown report formatters for AgentBenchKit."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from agentbenchkit.contracts.models import EvalReport
from agentbenchkit.reporting.redaction import redact_secrets

__all__ = [
    "format_report_json",
    "format_report_markdown",
]

_NEWLINE_RE = re.compile(r"[\r\n]+")
_BACKTICK_RUN_RE = re.compile(r"`+")


def _collapse_newlines(text: str) -> str:
    """Collapse CR/LF sequences into single spaces and trim outer whitespace."""
    return _NEWLINE_RE.sub(" ", text).strip()


def _escape_table_cell(value: str) -> str:
    """Escape a value so it cannot break a Markdown table row."""
    return _collapse_newlines(value).replace("|", r"\|")


def _inline_code(value: str) -> str:
    """Format ``value`` as a safe single-line CommonMark inline code span."""
    cleaned = _collapse_newlines(value)
    longest_run = max(
        (len(match.group(0)) for match in _BACKTICK_RUN_RE.finditer(cleaned)), default=0
    )
    fence = "`" * (longest_run + 1)
    if (
        cleaned.startswith("`")
        or cleaned.endswith("`")
        or (cleaned.startswith(" ") and cleaned.endswith(" ") and cleaned.strip())
    ):
        return f"{fence} {cleaned} {fence}"
    return f"{fence}{cleaned}{fence}"


def _truncate(text: str, max_length: int) -> str:
    """Truncate ``text`` cleanly to at most ``max_length`` characters."""
    if max_length <= 0:
        return ""
    if len(text) <= max_length:
        return text
    if max_length <= 3:
        return text[:max_length]
    return f"{text[: max_length - 3]}..."


def _prepare_payload(
    report: EvalReport,
    *,
    redact: bool,
    extra_redact_keys: Iterable[str],
) -> dict[str, Any]:
    """Convert ``report`` to a dict and apply secret redaction when enabled."""
    payload = report.to_dict()
    if redact:
        return dict(redact_secrets(payload, extra_keys=extra_redact_keys))
    return payload


def _format_optional_number(value: object, *, decimals: int | None = None) -> str:
    if value is None:
        return "-"
    if decimals is not None and isinstance(value, int | float) and not isinstance(value, bool):
        return f"{float(value):.{decimals}f}"
    return str(value)


def format_report_json(
    report: EvalReport,
    *,
    redact: bool = True,
    indent: int = 2,
    extra_redact_keys: Iterable[str] = (),
) -> str:
    """Serialize an :class:`EvalReport` as canonical deterministic UTF-8 JSON.

    Secret redaction is enabled by default (fail-closed) and applied before
    serialization. Pass ``redact=False`` only when unredacted output is
    explicitly required in a trusted context.
    """
    payload = _prepare_payload(report, redact=redact, extra_redact_keys=extra_redact_keys)
    return json.dumps(payload, indent=indent, sort_keys=True, ensure_ascii=False) + "\n"


def format_report_markdown(
    report: EvalReport,
    *,
    redact: bool = True,
    extra_redact_keys: Iterable[str] = (),
    max_message_length: int = 200,
) -> str:
    """Render an :class:`EvalReport` as concise, PR-friendly Markdown.

    Secret redaction is enabled by default (fail-closed) and applied to the
    entire report payload before truncation and rendering so secrets cannot be
    truncated into unrecognizable fragments.
    """
    if max_message_length < 0:
        raise ValueError(f"max_message_length must be non-negative, got {max_message_length}")

    payload = _prepare_payload(report, redact=redact, extra_redact_keys=extra_redact_keys)
    suite_name = str(payload["suite_name"])
    title = _collapse_newlines(suite_name) if suite_name.strip() else "Evaluation Report"
    schema_version = _collapse_newlines(str(payload["schema_version"]))
    created_at = _collapse_newlines(str(payload["created_at"]))

    summary: Mapping[str, Any] = payload["summary"]
    pass_rate_pct = f"{float(summary['pass_rate']) * 100:.1f}%"

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Schema version:** {schema_version}",
        f"- **Created at:** {created_at}",
        "",
        "## Summary",
        "",
        "| Total | Passed | Failed | Errors | Timeouts | Pass Rate |",
        "| --- | --- | --- | --- | --- | --- |",
        (
            f"| {summary['total']} | {summary['passed']} | {summary['failed']} "
            f"| {summary['errors']} | {summary['timeouts']} | {pass_rate_pct} |"
        ),
        "",
        "## Results",
        "",
    ]

    results: list[Mapping[str, Any]] = payload["results"]
    if not results:
        lines.append("_No task results recorded._")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Task | Status | Passed | Assertions | Duration (ms) | Tokens |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )

    non_passing: list[Mapping[str, Any]] = []
    for result in results:
        assertions: list[Mapping[str, Any]] = result["assertions"]
        passed_assertions = sum(1 for item in assertions if item["passed"])
        passed_flag = bool(result["passed"])
        if not passed_flag:
            non_passing.append(result)

        task_cell = _escape_table_cell(str(result["task_id"]))
        status_cell = _escape_table_cell(str(result["status"]))
        passed_cell = "PASS" if passed_flag else "FAIL"
        assertions_cell = f"{passed_assertions}/{len(assertions)}"
        duration_cell = _format_optional_number(result["duration_ms"], decimals=1)
        tokens_cell = _format_optional_number(result["total_tokens"])
        lines.append(
            f"| {task_cell} | {status_cell} | {passed_cell} "
            f"| {assertions_cell} | {duration_cell} | {tokens_cell} |"
        )

    if non_passing:
        lines.extend(["", "## Details"])
        for result in non_passing:
            task_label = _inline_code(str(result["task_id"]))
            status_label = _collapse_newlines(str(result["status"]))
            lines.extend(["", f"### {task_label} ({status_label})", ""])

            emitted = False
            error_value = result["error"]
            if error_value is not None:
                cleaned_error = _collapse_newlines(str(error_value))
                if cleaned_error:
                    lines.append(f"- **Error:** {_truncate(cleaned_error, max_message_length)}")
                    emitted = True

            for assertion in result["assertions"]:
                if assertion["passed"]:
                    continue
                name_label = _inline_code(str(assertion["name"]))
                raw_message = _collapse_newlines(str(assertion["message"]))
                message_text = (
                    _truncate(raw_message, max_message_length) if raw_message else "Failed"
                )
                lines.append(f"- **Assertion {name_label}:** {message_text}")
                emitted = True

            if not emitted:
                lines.append(f"- **Status:** {status_label}")

    return "\n".join(lines) + "\n"
