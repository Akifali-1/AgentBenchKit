"""Command-line interface entry point for AgentBenchKit.

Exit codes:
    0: success, validation passed, all evaluations passed, or no regression
    1: evaluation failure or regression detected
    2: usage, I/O, JSON, or schema validation error
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from agentbenchkit import __version__
from agentbenchkit.adapters.trace_importer import load_trace_jsonl
from agentbenchkit.config.loader import AssertionSpec, load_suite_json
from agentbenchkit.contracts.models import AgentRun, AssertionResult, EvalReport, EvalResult
from agentbenchkit.evaluators.outputs import (
    contains_text,
    exact_match,
    json_matches,
    matches_regex,
)
from agentbenchkit.evaluators.policies import (
    forbid_tools,
    max_latency_ms,
    max_tool_calls,
    max_total_tokens,
    require_state_before_tool,
)
from agentbenchkit.evaluators.tools import tool_called, tool_order
from agentbenchkit.reporting.compare import compare_reports, format_diff_markdown
from agentbenchkit.reporting.formatters import format_report_json, format_report_markdown
from agentbenchkit.reporting.io import load_report_json
from agentbenchkit.reporting.junit import format_report_junit_xml, write_github_step_summary
from agentbenchkit.reporting.redaction import redact_secrets

Evaluator = Callable[[AgentRun], AssertionResult]

_ASSERTION_FACTORIES: Final[dict[str, Callable[..., Evaluator]]] = {
    "exact_match": exact_match,
    "contains_text": contains_text,
    "matches_regex": matches_regex,
    "json_matches": json_matches,
    "tool_called": tool_called,
    "tool_order": tool_order,
    "forbid_tools": forbid_tools,
    "require_state_before_tool": require_state_before_tool,
    "max_tool_calls": max_tool_calls,
    "max_latency_ms": max_latency_ms,
    "max_total_tokens": max_total_tokens,
}

_EXIT_OK: Final[int] = 0
_EXIT_EVAL_FAILED: Final[int] = 1
_EXIT_INPUT_ERROR: Final[int] = 2

_EXIT_CODE_EPILOG: Final[str] = (
    "exit codes:\n"
    "  0  success, validation passed, all evals passed, or no regression\n"
    "  1  evaluation failure or regression detected\n"
    "  2  usage, I/O, JSON, or schema validation error"
)


def _print_error(message: str) -> None:
    sys.stderr.write(f"error: {message}\n")


def _write_output(text: str, output_path: Path | None) -> None:
    if output_path is None:
        sys.stdout.write(text)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8", newline="\n")


def _detect_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        return "trace"
    if suffix == ".json":
        return "suite"
    raise ValueError(
        f"cannot auto-detect file kind for {path!s}; "
        "expected .json (suite) or .jsonl (trace), or pass --kind"
    )


def _thaw_param(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_param(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_param(item) for item in value]
    return value


def _build_evaluator(spec: AssertionSpec, index: int) -> Evaluator:
    factory = _ASSERTION_FACTORIES.get(spec.type)
    if factory is None:
        raise ValueError(f"assertions[{index}]: unsupported assertion type {spec.type!r}")

    kwargs: dict[str, Any] = _thaw_param(spec.params)
    if spec.name is not None:
        if "name" in kwargs:
            raise ValueError(
                f"assertions[{index}] ({spec.type}): duplicate 'name' in assertion and params"
            )
        kwargs["name"] = spec.name

    try:
        return factory(**kwargs)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"assertions[{index}] ({spec.type}): {exc}") from exc


def _resolve_created_at(run: AgentRun) -> str:
    for event in reversed(run.trajectory):
        if event.timestamp is not None:
            return event.timestamp
    return datetime.now(UTC).isoformat()


def _parse_iso_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _resolve_report_created_at(runs: Sequence[AgentRun]) -> str:
    if len(runs) == 1:
        return _resolve_created_at(runs[0])
    timestamps = [
        event.timestamp for run in runs for event in run.trajectory if event.timestamp is not None
    ]
    if timestamps:
        try:
            return max(timestamps, key=_parse_iso_timestamp)
        except ValueError:
            return max(timestamps)
    return datetime.now(UTC).isoformat()


def _load_traces(trace_path: Path) -> tuple[list[AgentRun], dict[str, object], str]:
    if trace_path.is_dir():
        trace_files = sorted(
            (path for path in trace_path.glob("*.jsonl") if path.is_file()),
            key=lambda path: path.name,
        )
        if not trace_files:
            raise ValueError(f"no .jsonl trace files found in directory: {trace_path}")

        seen_task_ids: dict[str, Path] = {}
        runs: list[AgentRun] = []
        for path in trace_files:
            run = load_trace_jsonl(path)
            previous = seen_task_ids.get(run.task_id)
            if previous is not None:
                raise ValueError(
                    f"duplicate task_id {run.task_id!r} across traces: "
                    f"{previous.name} and {path.name}"
                )
            seen_task_ids[run.task_id] = path
            runs.append(run)

        metadata: dict[str, object] = {
            "source_trace_dir": str(trace_path),
            "source_traces": [str(path) for path in trace_files],
        }
        default_suite_name = trace_path.name or trace_path.resolve().name
        return runs, metadata, default_suite_name

    run = load_trace_jsonl(trace_path)
    return [run], {"source_trace": str(trace_path)}, trace_path.stem


def _cmd_validate(args: argparse.Namespace) -> int:
    target = Path(args.path)
    kind: str = args.kind
    try:
        resolved_kind = _detect_kind(target) if kind == "auto" else kind
        if resolved_kind == "suite":
            suite = load_suite_json(target)
            for index, spec in enumerate(suite.assertions):
                _build_evaluator(spec, index)
            sys.stdout.write(
                f"Valid suite '{suite.suite_name}' (schema {suite.schema_version}): "
                f"{len(suite.tasks)} task(s), {len(suite.assertions)} assertion(s)\n"
            )
        elif resolved_kind == "trace":
            run = load_trace_jsonl(target)
            sys.stdout.write(
                f"Valid trace '{run.task_id}' (status={run.status}): "
                f"{len(run.trajectory)} event(s), {len(run.tool_calls)} tool call(s)\n"
            )
        else:
            raise ValueError(f"unsupported kind: {resolved_kind!r}")
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        _print_error(str(exc))
        return _EXIT_INPUT_ERROR
    return _EXIT_OK


def _cmd_run(args: argparse.Namespace) -> int:
    trace_path = Path(args.trace_path)
    suite_path = Path(args.suite) if args.suite is not None else None
    output_path = Path(args.output) if args.output is not None else None
    redact = not args.no_redact

    try:
        runs, metadata, default_suite_name = _load_traces(trace_path)
        evaluators: list[Evaluator] = []
        if suite_path is not None:
            suite = load_suite_json(suite_path)
            evaluators = [
                _build_evaluator(spec, index) for index, spec in enumerate(suite.assertions)
            ]
            suite_name = suite.suite_name
            metadata["source_suite"] = str(suite_path)
        else:
            suite_name = default_suite_name

        eval_results: list[EvalResult] = []
        for run in runs:
            assertion_results: tuple[AssertionResult, ...] = ()
            if evaluators and run.status == "completed":
                assertion_results = tuple(evaluator(run) for evaluator in evaluators)
            eval_results.append(
                EvalResult(
                    task_id=run.task_id,
                    status=run.status,
                    assertions=assertion_results,
                    duration_ms=run.latency_ms,
                    error=run.error,
                    output=run.output,
                    prompt_tokens=run.prompt_tokens,
                    completion_tokens=run.completion_tokens,
                )
            )

        report = EvalReport(
            created_at=_resolve_report_created_at(runs),
            suite_name=suite_name,
            results=tuple(eval_results),
            metadata=metadata,
        )

        output_format: str = args.format
        if output_format == "json":
            rendered = format_report_json(report, redact=redact)
        elif output_format == "markdown":
            rendered = format_report_markdown(report, redact=redact)
        elif output_format == "junit":
            rendered = format_report_junit_xml(report, redact=redact)
        else:
            raise ValueError(f"unsupported output format: {output_format!r}")

        if args.github_step_summary:
            summary_markdown = (
                rendered
                if output_format == "markdown"
                else format_report_markdown(report, redact=redact)
            )
            write_github_step_summary(summary_markdown)

        _write_output(rendered, output_path)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        _print_error(str(exc))
        return _EXIT_INPUT_ERROR

    all_passed = report.passed == report.total and report.errors == 0 and report.timeouts == 0
    return _EXIT_OK if all_passed else _EXIT_EVAL_FAILED


def _cmd_compare(args: argparse.Namespace) -> int:
    baseline_path = Path(args.baseline)
    candidate_path = Path(args.candidate)
    output_path = Path(args.output) if args.output is not None else None

    try:
        baseline = load_report_json(baseline_path)
        candidate = load_report_json(candidate_path)
        diff = compare_reports(
            baseline,
            candidate,
            max_pass_rate_drop=args.max_pass_rate_drop,
            max_latency_increase_pct=args.max_latency_increase_pct,
            max_token_increase_pct=args.max_token_increase_pct,
        )

        output_format: str = args.format
        if output_format == "json":
            rendered = json.dumps(diff.to_dict(), indent=2, sort_keys=True, ensure_ascii=False)
            rendered += "\n"
        elif output_format == "markdown":
            rendered = format_diff_markdown(diff)
        else:
            raise ValueError(f"unsupported output format: {output_format!r}")

        if args.github_step_summary:
            raw_summary = rendered if output_format == "markdown" else format_diff_markdown(diff)
            write_github_step_summary(str(redact_secrets(raw_summary)))

        _write_output(rendered, output_path)
    except (OSError, TypeError, ValueError) as exc:
        _print_error(str(exc))
        return _EXIT_INPUT_ERROR

    return _EXIT_EVAL_FAILED if diff.has_regression else _EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level AgentBenchKit argument parser."""
    parser = argparse.ArgumentParser(
        prog="agentbenchkit",
        description=(
            "Deterministic evaluation and regression testing toolkit for AI agents, "
            "tool calls, and execution trajectories."
        ),
        epilog=_EXIT_CODE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="{validate,run,compare}")

    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate a suite JSON or trace JSONL file.",
        description="Validate an evaluation suite (.json) or offline trace (.jsonl) file.",
        epilog=_EXIT_CODE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    validate_parser.add_argument("path", help="Path to a suite JSON or trace JSONL file.")
    validate_parser.add_argument(
        "--kind",
        choices=("auto", "suite", "trace"),
        default="auto",
        help="Input file kind (default: auto-detect from extension).",
    )
    validate_parser.set_defaults(func=_cmd_validate)

    run_parser = subparsers.add_parser(
        "run",
        help="Evaluate recorded offline trace(s) against optional suite assertions.",
        description=(
            "Load a recorded JSONL trace file or a directory of JSONL traces offline, "
            "optionally run deterministic assertions from a suite JSON file, and emit "
            "an evaluation report."
        ),
        epilog=_EXIT_CODE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    run_parser.add_argument(
        "trace_path",
        help="Path to a recorded JSONL trace file or a directory containing .jsonl files.",
    )
    run_parser.add_argument(
        "--suite",
        default=None,
        help="Optional suite JSON file supplying deterministic assertions.",
    )
    run_parser.add_argument(
        "--format",
        choices=("json", "markdown", "junit"),
        default="json",
        help="Report output format (default: json).",
    )
    run_parser.add_argument(
        "--output",
        default=None,
        help="Optional file path to write the rendered report (default: stdout).",
    )
    run_parser.add_argument(
        "--no-redact",
        action="store_true",
        help="Disable default secret redaction in rendered report output.",
    )
    run_parser.add_argument(
        "--github-step-summary",
        action="store_true",
        help="Append a Markdown report summary to the file at GITHUB_STEP_SUMMARY.",
    )
    run_parser.set_defaults(func=_cmd_run)

    compare_parser = subparsers.add_parser(
        "compare",
        help="Compare baseline and candidate evaluation reports for regressions.",
        description=(
            "Compare two canonical JSON evaluation reports and return exit code 1 "
            "when any regression or configured threshold violation is detected."
        ),
        epilog=_EXIT_CODE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    compare_parser.add_argument("baseline", help="Path to baseline report JSON.")
    compare_parser.add_argument("candidate", help="Path to candidate report JSON.")
    compare_parser.add_argument(
        "--max-pass-rate-drop",
        type=float,
        default=0.0,
        help="Maximum allowed aggregate pass-rate drop in [0.0, 1.0] (default: 0.0).",
    )
    compare_parser.add_argument(
        "--max-latency-increase-pct",
        type=float,
        default=None,
        help="Maximum allowed mean latency increase percentage.",
    )
    compare_parser.add_argument(
        "--max-token-increase-pct",
        type=float,
        default=None,
        help="Maximum allowed mean total-token increase percentage.",
    )
    compare_parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Diff output format (default: json).",
    )
    compare_parser.add_argument(
        "--output",
        default=None,
        help="Optional file path to write the rendered diff (default: stdout).",
    )
    compare_parser.add_argument(
        "--github-step-summary",
        action="store_true",
        help="Append a redacted Markdown diff summary to the file at GITHUB_STEP_SUMMARY.",
    )
    compare_parser.set_defaults(func=_cmd_compare)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the AgentBenchKit CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Callable[[argparse.Namespace], int] | None = getattr(args, "func", None)
    if handler is None:
        return _EXIT_OK
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
