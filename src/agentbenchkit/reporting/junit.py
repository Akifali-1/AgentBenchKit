"""JUnit XML and GitHub Actions step summary formatters for evaluation reports."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from xml.etree import ElementTree as ET

from agentbenchkit.contracts.models import EvalReport, EvalResult
from agentbenchkit.reporting.redaction import redact_secrets

__all__ = [
    "format_report_junit_xml",
    "write_github_step_summary",
]

_DEFAULT_SUITE_NAME = "agentbenchkit"
_GITHUB_STEP_SUMMARY_ENV = "GITHUB_STEP_SUMMARY"

# XML 1.0 permits #x9 | #xA | #xD | [#x20-#xD7FF] | [#xE000-#xFFFD] | [#x10000-#x10FFFF].
# Strip all other control characters, lone surrogates, and noncharacters.
_ILLEGAL_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _coerce_extra_keys(extra_redact_keys: Iterable[str]) -> tuple[str, ...]:
    """Validate and materialize ``extra_redact_keys`` for repeated redaction calls."""
    if isinstance(extra_redact_keys, (str, bytes)):
        msg = "extra_redact_keys must be an iterable of key names, not a str or bytes"
        raise TypeError(msg)
    return tuple(extra_redact_keys)


def _strip_illegal_xml_chars(text: str) -> str:
    """Remove characters that are illegal in XML 1.0 documents."""
    return _ILLEGAL_XML_CHARS_RE.sub("", text)


def _sanitize_text(
    text: str,
    *,
    redact: bool,
    extra_redact_keys: tuple[str, ...],
) -> str:
    """Optionally redact secrets and strip illegal XML 1.0 control characters."""
    value = str(redact_secrets(text, extra_keys=extra_redact_keys)) if redact else text
    return _strip_illegal_xml_chars(value)


def _format_seconds(duration_ms: float | None) -> str:
    """Format a millisecond duration as JUnit seconds with millisecond precision."""
    if duration_ms is None:
        return "0.000"
    return f"{duration_ms / 1000.0:.3f}"


def _first_non_empty_line(text: str, fallback: str) -> str:
    """Return the first non-blank line of ``text``, or ``fallback`` if none exists."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return fallback


def _format_failed_assertions(
    result: EvalResult,
    *,
    redact: bool,
    extra_redact_keys: tuple[str, ...],
) -> tuple[str, str]:
    """Build ``(message, body)`` strings describing failed assertions for ``result``."""
    lines: list[str] = []
    first_summary: str | None = None
    failed_count = 0

    for assertion in result.assertions:
        if assertion.passed:
            continue
        failed_count += 1
        name = _sanitize_text(
            assertion.name,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        detail = _sanitize_text(
            assertion.message,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        if detail:
            lines.append(f"{name}: {detail}")
            if first_summary is None:
                first_summary = f"{name}: {_first_non_empty_line(detail, 'assertion failed')}"
        else:
            lines.append(name)
            if first_summary is None:
                first_summary = f"Assertion failed: {name}"

    if failed_count == 0:
        fallback = "Task failed"
        return fallback, fallback
    if failed_count == 1 and first_summary is not None:
        return first_summary, "\n".join(lines)
    return f"{failed_count} assertions failed", "\n".join(lines)


def _append_result_outcome(
    testcase: ET.Element,
    result: EvalResult,
    *,
    redact: bool,
    extra_redact_keys: tuple[str, ...],
) -> None:
    """Attach ``<error>``, ``<failure>``, and optional ``<system-out>`` elements."""
    if result.status in {"error", "timeout"}:
        fallback = "Task timed out" if result.status == "timeout" else "Task failed with an error"
        raw_error = result.error if result.error is not None else ""
        body = _sanitize_text(
            raw_error,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        if not body.strip():
            body = fallback
        message = _first_non_empty_line(body, fallback)
        error_elem = ET.SubElement(
            testcase,
            "error",
            attrib={"type": result.status, "message": message},
        )
        error_elem.text = body
    elif result.status == "failed":
        error_body = (
            _sanitize_text(
                result.error,
                redact=redact,
                extra_redact_keys=extra_redact_keys,
            )
            if result.error is not None
            else ""
        )
        assertion_message, assertion_body = _format_failed_assertions(
            result,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        has_failed_assertions = any(not assertion.passed for assertion in result.assertions)
        parts: list[str] = []
        if error_body.strip():
            parts.append(error_body)
        if has_failed_assertions:
            parts.append(assertion_body)
        if error_body.strip():
            message = _first_non_empty_line(error_body, "Task failed")
        elif has_failed_assertions:
            message = assertion_message
        else:
            message = "Task failed"
        failure_elem = ET.SubElement(
            testcase,
            "failure",
            attrib={"type": "task_failure", "message": message},
        )
        failure_elem.text = "\n".join(parts) if parts else message
    elif not result.passed:
        message, body = _format_failed_assertions(
            result,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        failure_elem = ET.SubElement(
            testcase,
            "failure",
            attrib={"type": "assertion_failure", "message": message},
        )
        failure_elem.text = body

    if result.output:
        sanitized_output = _sanitize_text(
            result.output,
            redact=redact,
            extra_redact_keys=extra_redact_keys,
        )
        if sanitized_output:
            sys_out = ET.SubElement(testcase, "system-out")
            sys_out.text = sanitized_output


def format_report_junit_xml(
    report: EvalReport,
    *,
    redact: bool = True,
    extra_redact_keys: Iterable[str] = (),
) -> str:
    """Render an :class:`EvalReport` as a UTF-8 JUnit XML ``<testsuite>`` string.

    Sensitive values are redacted by default using :func:`redact_secrets`
    (fail-closed). Illegal XML 1.0 control characters are stripped so messy
    agent outputs always produce well-formed XML.
    """
    extra_keys = _coerce_extra_keys(extra_redact_keys)

    raw_suite_name = report.suite_name or _DEFAULT_SUITE_NAME
    suite_name = (
        _sanitize_text(
            raw_suite_name,
            redact=redact,
            extra_redact_keys=extra_keys,
        )
        or _DEFAULT_SUITE_NAME
    )
    timestamp = _sanitize_text(
        report.created_at,
        redact=redact,
        extra_redact_keys=extra_keys,
    )

    observed_durations = [
        result.duration_ms for result in report.results if result.duration_ms is not None
    ]
    total_duration_ms = sum(observed_durations) if observed_durations else None

    testsuite = ET.Element(
        "testsuite",
        attrib={
            "name": suite_name,
            "tests": str(report.total),
            "failures": str(report.failed),
            "errors": str(report.errors + report.timeouts),
            "skipped": "0",
            "timestamp": timestamp,
            "time": _format_seconds(total_duration_ms),
        },
    )

    for result in report.results:
        task_name = _sanitize_text(
            result.task_id,
            redact=redact,
            extra_redact_keys=extra_keys,
        )
        testcase = ET.SubElement(
            testsuite,
            "testcase",
            attrib={
                "classname": suite_name,
                "name": task_name,
                "time": _format_seconds(result.duration_ms),
            },
        )
        _append_result_outcome(
            testcase,
            result,
            redact=redact,
            extra_redact_keys=extra_keys,
        )

    ET.indent(testsuite, space="  ")
    xml_text = ET.tostring(testsuite, encoding="unicode", xml_declaration=True)
    return f"{xml_text}\n"


def write_github_step_summary(
    markdown: str,
    *,
    summary_path: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Append UTF-8 Markdown to a GitHub Actions step summary file.

    Uses ``summary_path`` when provided, otherwise reads
    ``GITHUB_STEP_SUMMARY`` from ``env`` (defaulting to :data:`os.environ`).
    Raises :class:`ValueError` when no non-blank path is configured.
    """
    if summary_path is not None:
        raw_path = str(summary_path)
    else:
        environ = os.environ if env is None else env
        raw_path = environ.get(_GITHUB_STEP_SUMMARY_ENV, "")

    if not raw_path or not raw_path.strip():
        msg = (
            "GitHub step summary path is not configured; "
            f"pass summary_path or set {_GITHUB_STEP_SUMMARY_ENV}"
        )
        raise ValueError(msg)

    target = Path(raw_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = "" if not markdown else (markdown if markdown.endswith("\n") else f"{markdown}\n")
    with target.open("a", encoding="utf-8") as handle:
        handle.write(content)
    return target
