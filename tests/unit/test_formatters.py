"""Unit tests for JSON and Markdown report formatters."""

from __future__ import annotations

import json

import pytest

from agentbenchkit.contracts.models import AssertionResult, EvalReport, EvalResult
from agentbenchkit.reporting.formatters import format_report_json, format_report_markdown
from agentbenchkit.reporting.redaction import DEFAULT_REDACTION_REPLACEMENT


def _fake_api_key() -> str:
    return "sk-" + "FAKEdummyReport00000000"


def _fake_custom_secret() -> str:
    return "val-" + "CUSTOMdummySecret0000"


def _mixed_report() -> EvalReport:
    return EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="nightly-regression",
        results=(
            EvalResult(
                task_id="task-pass-1",
                status="completed",
                assertions=(
                    AssertionResult(name="exact_match", passed=True, message="ok"),
                    AssertionResult(name="no_errors", passed=True, message="ok"),
                ),
                duration_ms=120.5,
                prompt_tokens=100,
                completion_tokens=50,
            ),
            EvalResult(
                task_id="task-pass-2",
                status="completed",
                assertions=(AssertionResult(name="format_ok", passed=True, message="ok"),),
                duration_ms=80.0,
                prompt_tokens=40,
                completion_tokens=20,
            ),
            EvalResult(
                task_id="task-pass-3",
                status="completed",
                assertions=(AssertionResult(name="valid_json", passed=True, message="ok"),),
                duration_ms=50.25,
            ),
            EvalResult(
                task_id="task-fail-4",
                status="completed",
                assertions=(
                    AssertionResult(name="passed_check", passed=True, message="ok"),
                    AssertionResult(
                        name="contains_answer",
                        passed=False,
                        message="Missing expected text from output",
                    ),
                ),
                duration_ms=210.0,
                error="assertion mismatch",
                prompt_tokens=90,
                completion_tokens=30,
            ),
        ),
        metadata={"z_key": "last", "a_key": "first", "label": "café"},
    )


def test_format_report_json_deterministic_sorted_utf8_trailing_newline() -> None:
    report = _mixed_report()

    first = format_report_json(report)
    second = format_report_json(report)

    assert first == second
    assert first.endswith("\n")
    assert not first.endswith("\n\n")
    assert "café" in first
    assert "\\u00e9" not in first

    parsed = json.loads(first)
    assert list(parsed.keys()) == sorted(parsed.keys())
    assert list(parsed["metadata"].keys()) == ["a_key", "label", "z_key"]
    assert list(parsed["summary"].keys()) == sorted(parsed["summary"].keys())
    assert parsed["summary"] == {
        "errors": 0,
        "failed": 1,
        "pass_rate": 0.75,
        "passed": 3,
        "timeouts": 0,
        "total": 4,
    }


def test_format_report_json_custom_indent() -> None:
    report = EvalReport(created_at="2026-01-15T12:00:00Z", suite_name="indent-check")
    rendered = format_report_json(report, indent=4)
    assert '\n    "created_at":' in rendered
    assert rendered.endswith("\n")


def test_format_report_json_redacts_by_default_and_allows_opt_out() -> None:
    secret = _fake_api_key()
    custom_secret = _fake_custom_secret()
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="redaction-suite",
        results=(
            EvalResult(
                task_id="task-secret",
                status="error",
                error=f"failed with token={secret} and tenant_key={custom_secret}",
                output=f"Bearer {secret}",
                assertions=(
                    AssertionResult(
                        name="no_leak",
                        passed=False,
                        message=f"leaked {secret}",
                        evidence={"api_key": secret, "tenant_key": custom_secret},
                    ),
                ),
            ),
        ),
        metadata={"api_key": secret, "tenant_key": custom_secret},
    )

    redacted = format_report_json(report)
    assert secret not in redacted
    assert DEFAULT_REDACTION_REPLACEMENT in redacted
    assert custom_secret in redacted

    extra_redacted = format_report_json(report, extra_redact_keys=("tenant_key",))
    assert secret not in extra_redacted
    assert custom_secret not in extra_redacted
    extra_parsed = json.loads(extra_redacted)
    assert extra_parsed["metadata"]["api_key"] == DEFAULT_REDACTION_REPLACEMENT
    assert extra_parsed["metadata"]["tenant_key"] == DEFAULT_REDACTION_REPLACEMENT

    raw = format_report_json(report, redact=False)
    assert secret in raw
    assert custom_secret in raw


def test_format_report_markdown_empty_suite_and_blank_name() -> None:
    report = EvalReport(created_at="2026-01-15T12:00:00Z", suite_name="   ")

    md = format_report_markdown(report)

    assert md.startswith("# Evaluation Report\n")
    assert "- **Schema version:** 1.0" in md
    assert "- **Created at:** 2026-01-15T12:00:00Z" in md
    assert "| 0 | 0 | 0 | 0 | 0 | 0.0% |" in md
    assert "_No task results recorded._" in md
    assert "## Details" not in md
    assert md.endswith("\n")


def test_format_report_markdown_all_pass_suite_omits_details() -> None:
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="all-green",
        results=(
            EvalResult(
                task_id="task-1",
                status="completed",
                assertions=(AssertionResult(name="ok", passed=True),),
                duration_ms=42.0,
                prompt_tokens=10,
                completion_tokens=5,
            ),
        ),
    )

    md = format_report_markdown(report)

    assert "# all-green" in md
    assert "| 1 | 1 | 0 | 0 | 0 | 100.0% |" in md
    assert "| task-1 | completed | PASS | 1/1 | 42.0 | 15 |" in md
    assert "## Details" not in md


def test_format_report_markdown_mixed_suite_summary_and_details() -> None:
    report = _mixed_report()

    md = format_report_markdown(report)

    assert "# nightly-regression" in md
    assert "| 4 | 3 | 1 | 0 | 0 | 75.0% |" in md
    assert "| task-pass-1 | completed | PASS | 2/2 | 120.5 | 150 |" in md
    assert "| task-pass-3 | completed | PASS | 1/1 | 50.2 | - |" in md
    assert "| task-fail-4 | completed | FAIL | 1/2 | 210.0 | 120 |" in md
    assert "## Details" in md
    assert "### `task-fail-4` (completed)" in md
    assert "- **Error:** assertion mismatch" in md
    assert "- **Assertion `contains_answer`:** Missing expected text from output" in md
    assert "passed_check" not in md
    assert "task-pass-1`" not in md


def test_format_report_markdown_handles_error_timeout_and_blank_assertion_message() -> None:
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="failures",
        results=(
            EvalResult(task_id="t-timeout", status="timeout"),
            EvalResult(
                task_id="t-error",
                status="error",
                error="boom",
                assertions=(AssertionResult(name="check_a", passed=False, message=""),),
            ),
        ),
    )

    md = format_report_markdown(report)

    assert "| 2 | 0 | 0 | 1 | 1 | 0.0% |" in md
    assert "### `t-timeout` (timeout)\n\n- **Status:** timeout" in md
    assert "### `t-error` (error)" in md
    assert "- **Error:** boom" in md
    assert "- **Assertion `check_a`:** Failed" in md


def test_format_report_markdown_escapes_pipes_collapses_newlines_and_backticks() -> None:
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="Line1\nLine2",
        results=(
            EvalResult(
                task_id="task|with`tick\nline2",
                status="failed",
                error="line one\r\nline two",
                assertions=(
                    AssertionResult(
                        name="check`name",
                        passed=False,
                        message="bad\nvalue | here",
                    ),
                ),
            ),
        ),
    )

    md = format_report_markdown(report)

    assert md.startswith("# Line1 Line2\n")
    assert "| task\\|with`tick line2 | failed | FAIL | 0/1 | - | - |" in md
    assert "### ``task|with`tick line2`` (failed)" in md
    assert "- **Error:** line one line two" in md
    assert "- **Assertion ``check`name``:** bad value | here" in md


def test_format_report_markdown_redacts_before_truncating_and_supports_opt_out() -> None:
    secret = _fake_api_key()
    custom_secret = _fake_custom_secret()
    prefix = "prefix " * 5
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="sec-md",
        results=(
            EvalResult(
                task_id="t-sec",
                status="error",
                error=f"{prefix}{secret} trailing",
                assertions=(
                    AssertionResult(
                        name="custom_check",
                        passed=False,
                        message=f"tenant_key={custom_secret} extra details here",
                    ),
                ),
            ),
        ),
    )

    redacted = format_report_markdown(report, max_message_length=50)
    assert secret[:10] not in redacted
    assert DEFAULT_REDACTION_REPLACEMENT in redacted
    assert custom_secret in redacted

    extra_redacted = format_report_markdown(
        report,
        extra_redact_keys=(key for key in ("tenant_key",)),
        max_message_length=50,
    )
    assert secret[:10] not in extra_redacted
    assert custom_secret not in extra_redacted
    assert "tenant_key=[REDACTED]" in extra_redacted

    error_line = next(
        line for line in extra_redacted.splitlines() if line.startswith("- **Error:**")
    )
    assert len(error_line.removeprefix("- **Error:** ")) <= 50
    assert error_line.endswith("...")

    raw = format_report_markdown(report, redact=False, max_message_length=200)
    assert secret in raw
    assert custom_secret in raw


@pytest.mark.parametrize(
    ("text_length", "limit", "expected_len"),
    [
        (20, 0, 0),
        (20, 2, 2),
        (20, 3, 3),
        (20, 10, 10),
    ],
)
def test_format_report_markdown_truncation_edge_cases(
    text_length: int,
    limit: int,
    expected_len: int,
) -> None:
    report = EvalReport(
        created_at="2026-01-15T12:00:00Z",
        suite_name="trunc",
        results=(EvalResult(task_id="t-1", status="error", error="x" * text_length),),
    )

    md = format_report_markdown(report, max_message_length=limit)
    error_line = next(line for line in md.splitlines() if line.startswith("- **Error:**"))
    rendered_error = error_line.removeprefix("- **Error:**")
    if expected_len == 0:
        assert rendered_error.strip() == ""
    else:
        assert len(rendered_error.strip()) == expected_len


def test_format_report_markdown_rejects_negative_max_message_length() -> None:
    report = EvalReport(created_at="2026-01-15T12:00:00Z", suite_name="bad")
    with pytest.raises(ValueError, match="non-negative"):
        format_report_markdown(report, max_message_length=-1)
