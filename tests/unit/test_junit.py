"""Unit tests for JUnit XML and GitHub Actions step summary formatters."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from agentbenchkit.contracts.models import AssertionResult, EvalReport, EvalResult
from agentbenchkit.reporting.junit import format_report_junit_xml, write_github_step_summary


def _fake_api_key() -> str:
    return "sk-" + "dummyUNITtest0000000000"


def _fake_custom_secret() -> str:
    return "cust_" + "FAKEvalue0000000000"


def _make_report(
    results: tuple[EvalResult, ...] = (),
    *,
    suite_name: str = "smoke-suite",
    created_at: str = "2027-01-01T00:00:00Z",
) -> EvalReport:
    return EvalReport(
        created_at=created_at,
        suite_name=suite_name,
        results=results,
    )


def _parse_xml(data: str | bytes) -> ET.Element:
    """Parse XML produced locally by :func:`format_report_junit_xml`."""
    return ET.fromstring(data)  # noqa: S314


def test_empty_suite_produces_valid_junit_xml() -> None:
    report = _make_report(suite_name="")
    xml_text = format_report_junit_xml(report)

    assert xml_text.startswith("<?xml version='1.0' encoding='utf-8'?>")
    root = _parse_xml(xml_text.encode("utf-8"))
    assert root.tag == "testsuite"
    assert root.attrib == {
        "name": "agentbenchkit",
        "tests": "0",
        "failures": "0",
        "errors": "0",
        "skipped": "0",
        "timestamp": "2027-01-01T00:00:00Z",
        "time": "0.000",
    }
    assert root.findall("testcase") == []


def test_all_pass_suite_sums_durations() -> None:
    report = _make_report(
        (
            EvalResult(
                task_id="task-1",
                status="completed",
                duration_ms=125.0,
                assertions=(AssertionResult(name="exact_match", passed=True),),
            ),
            EvalResult(
                task_id="task-2",
                status="completed",
                duration_ms=None,
            ),
            EvalResult(
                task_id="task-3",
                status="completed",
                duration_ms=375.0,
            ),
        )
    )
    root = _parse_xml(format_report_junit_xml(report))
    assert root.attrib["name"] == "smoke-suite"
    assert root.attrib["tests"] == "3"
    assert root.attrib["failures"] == "0"
    assert root.attrib["errors"] == "0"
    assert root.attrib["skipped"] == "0"
    assert root.attrib["time"] == "0.500"

    cases = root.findall("testcase")
    assert len(cases) == 3
    assert [case.attrib["name"] for case in cases] == ["task-1", "task-2", "task-3"]
    assert [case.attrib["classname"] for case in cases] == [
        "smoke-suite",
        "smoke-suite",
        "smoke-suite",
    ]
    assert [case.attrib["time"] for case in cases] == ["0.125", "0.000", "0.375"]
    for case in cases:
        assert case.find("failure") is None
        assert case.find("error") is None


def test_failed_assertions_map_to_assertion_failure() -> None:
    report = _make_report(
        (
            EvalResult(
                task_id="task-assert-fail",
                status="completed",
                duration_ms=42.0,
                assertions=(
                    AssertionResult(name="schema_ok", passed=True),
                    AssertionResult(
                        name="contains_answer",
                        passed=False,
                        message="expected 42 in output",
                    ),
                    AssertionResult(
                        name="no_refusal",
                        passed=False,
                        message="",
                    ),
                ),
            ),
        )
    )
    root = _parse_xml(format_report_junit_xml(report))
    assert root.attrib["tests"] == "1"
    assert root.attrib["failures"] == "1"
    assert root.attrib["errors"] == "0"

    failure = root.find("testcase/failure")
    assert failure is not None
    assert failure.attrib["type"] == "assertion_failure"
    assert failure.attrib["message"] == "2 assertions failed"
    assert failure.text is not None
    assert "contains_answer: expected 42 in output" in failure.text
    assert "no_refusal" in failure.text
    assert "schema_ok" not in failure.text


def test_single_failed_assertion_and_failed_status() -> None:
    report = _make_report(
        (
            EvalResult(
                task_id="task-single",
                status="completed",
                assertions=(
                    AssertionResult(name="tool_used", passed=False, message="missing search"),
                ),
            ),
            EvalResult(
                task_id="task-status-failed",
                status="failed",
                error="agent returned non-zero exit",
            ),
        )
    )
    root = _parse_xml(format_report_junit_xml(report))
    assert root.attrib["tests"] == "2"
    assert root.attrib["failures"] == "2"
    assert root.attrib["errors"] == "0"

    failures = root.findall("testcase/failure")
    assert failures[0].attrib["type"] == "assertion_failure"
    assert failures[0].attrib["message"] == "tool_used: missing search"
    assert failures[1].attrib["type"] == "task_failure"
    assert failures[1].attrib["message"] == "agent returned non-zero exit"


def test_error_and_timeout_map_to_error_elements() -> None:
    report = _make_report(
        (
            EvalResult(
                task_id="task-error",
                status="error",
                error="ValueError: boom\nTraceback line 2",
            ),
            EvalResult(
                task_id="task-timeout",
                status="timeout",
                error=None,
            ),
        )
    )
    root = _parse_xml(format_report_junit_xml(report))
    assert root.attrib["tests"] == "2"
    assert root.attrib["failures"] == "0"
    assert root.attrib["errors"] == "2"

    errors = root.findall("testcase/error")
    assert len(errors) == 2
    assert errors[0].attrib["type"] == "error"
    assert errors[0].attrib["message"] == "ValueError: boom"
    assert errors[0].text == "ValueError: boom\nTraceback line 2"
    assert errors[1].attrib["type"] == "timeout"
    assert errors[1].attrib["message"] == "Task timed out"
    assert errors[1].text == "Task timed out"


def test_escapes_xml_special_chars_and_strips_illegal_control_chars() -> None:
    messy_output = 'a < b & c > d "q"\'\x00\x07\x0b\x0c\x1f\t\nok'
    report = _make_report(
        (
            EvalResult(
                task_id="task<&>",
                status="error",
                error=messy_output,
                output=messy_output,
            ),
        ),
        suite_name="suite<&>",
    )
    xml_text = format_report_junit_xml(report)
    root = _parse_xml(xml_text.encode("utf-8"))

    assert root.attrib["name"] == "suite<&>"
    case = root.find("testcase")
    assert case is not None
    assert case.attrib["name"] == "task<&>"

    error = case.find("error")
    assert error is not None
    expected = 'a < b & c > d "q"\'\t\nok'
    assert error.text == expected

    sys_out = case.find("system-out")
    assert sys_out is not None
    assert sys_out.text == expected


def test_redacts_secrets_by_default_and_allows_opt_out() -> None:
    api_key = _fake_api_key()
    custom_secret = _fake_custom_secret()
    report = _make_report(
        (
            EvalResult(
                task_id="task-secret",
                status="completed",
                assertions=(
                    AssertionResult(
                        name="no_leak",
                        passed=False,
                        message=f"leaked={api_key} tenant_secret_code={custom_secret}",
                    ),
                ),
                output=f"Authorization: Bearer {api_key}",
            ),
        )
    )

    redacted_xml = format_report_junit_xml(report, extra_redact_keys=["tenant_secret_code"])
    assert api_key not in redacted_xml
    assert custom_secret not in redacted_xml
    assert "[REDACTED]" in redacted_xml

    unredacted_xml = format_report_junit_xml(report, redact=False)
    assert api_key in unredacted_xml
    assert custom_secret in unredacted_xml


def test_rejects_string_extra_redact_keys() -> None:
    report = _make_report()
    with pytest.raises(TypeError, match="extra_redact_keys"):
        format_report_junit_xml(report, extra_redact_keys="api_key")


def test_write_github_step_summary_appends_with_trailing_newline(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "summary.md"

    returned1 = write_github_step_summary("## Eval Summary", summary_path=target)
    returned2 = write_github_step_summary("- Passed: 3\n", summary_path=str(target))
    returned3 = write_github_step_summary("", summary_path=target)

    assert returned1 == target
    assert returned2 == target
    assert returned3 == target
    assert target.read_text(encoding="utf-8") == "## Eval Summary\n- Passed: 3\n"


def test_write_github_step_summary_uses_env_and_rejects_missing_path(
    tmp_path: Path,
) -> None:
    target = tmp_path / "gh_summary.md"
    result = write_github_step_summary("ok", env={"GITHUB_STEP_SUMMARY": str(target)})
    assert result == target
    assert target.read_text(encoding="utf-8") == "ok\n"

    with pytest.raises(ValueError, match="GITHUB_STEP_SUMMARY"):
        write_github_step_summary("ok", env={})

    with pytest.raises(ValueError, match="GITHUB_STEP_SUMMARY"):
        write_github_step_summary("ok", summary_path="   ")
