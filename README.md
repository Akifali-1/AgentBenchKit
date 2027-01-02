# AgentBenchKit

[![CI](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml)
[![CodeQL](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

A lightweight, deterministic evaluation and regression testing toolkit for AI agents, tool calls, and execution trajectories — designed to run offline in CI without requiring an LLM judge.

> **Project status:** Pre-alpha (`0.0.1.dev0`, `main` at `982d093`). Core Python modules for contracts, deterministic evaluators, offline runner (with timeouts, retry/backoff, and bounded concurrency), content-addressed evaluation cache, secret redaction, report formatters, report JSON loading, regression comparison, metrics, JSONL trace import, JSON suite config loading, public API re-exports, and CLI subcommands (`validate`, `run`, `compare`) are **implemented on `main`**. Multi-turn contracts, broader synthetic fixture suites, and the first PyPI release remain **planned/open** (see [docs/roadmap.md](docs/roadmap.md)). This package is **not yet published on PyPI** and has **no GitHub release yet**.

## What AgentBenchKit Solves

Testing multi-step AI agents in pull-request CI is often slow, expensive, and non-deterministic when every check depends on live model APIs or LLM-as-a-judge scoring. AgentBenchKit focuses on the deterministic layer:

- **Typed evaluation contracts** for tasks, tool calls, trajectory events, agent runs, assertions, and reports.
- **Deterministic assertions** covering output matching, tool-call counts/arguments/ordering, trajectory state policies, and latency/token/tool budgets.
- **Offline regression testing** comparing baseline and candidate evaluation reports to detect pass-rate drops, newly failing tasks, and latency/token regressions.
- **Framework-independent trace import** via normalized JSONL and optional OpenTelemetry-shaped span records.
- **Fail-closed reporting** with secret redaction enabled by default across JSON, Markdown, and JUnit XML outputs.

## Architecture Overview

See [docs/architecture.md](docs/architecture.md) for the full module layout and export boundaries. The package follows a zero-runtime-dependency, standard-library-first `src/` layout targeting Python 3.11+:

- `agentbenchkit` — top-level re-exports (`__version__`, core contracts, `EvalRunner`, `AgentAdapter`, `CallableAgentAdapter`).
- `agentbenchkit.contracts` — immutable typed data models and schema validation (`SCHEMA_VERSION = "1.0"`).
- `agentbenchkit.evaluators` — re-exports deterministic output matchers (`exact_match`, `contains_text`, `matches_regex`, `json_matches`, `OutputEvaluator`), tool-call assertions (`tool_called`, `tool_order`), and policy/budget assertions (`forbid_tools`, `require_state_before_tool`, `max_tool_calls`, `max_latency_ms`, `max_total_tokens`) from `outputs`, `tools`, and `policies`.
- `agentbenchkit.runners` — offline runner (`EvalRunner`, `AgentAdapter`, `CallableAgentAdapter`, `EvaluatorFn`), cross-platform thread-based timeouts, structured error capture, retry/backoff (`RetryPolicy`, `compute_backoff_delay`; `retry.py` also defines `RETRYABLE_DEFAULT_STATUSES` and `should_retry_status`), and bounded concurrent suite execution (`max_workers`).
- `agentbenchkit.reporting` — re-exports recursive secret redaction (`redact_secrets`, `is_sensitive_key`), `formatters` (JSON/Markdown), `compare` (regression diffing), `metrics` (latency, tokens, offline cost), and `junit` (JUnit XML & GitHub step summary). Canonical JSON report loading (`load_report_json`, `report_from_dict`) lives in `agentbenchkit.reporting.io`.
- `agentbenchkit.adapters` — JSONL and OpenTelemetry-shaped trace importer (`load_trace_jsonl`, `load_trace_records`, `event_from_mapping`).
- `agentbenchkit.config` — standard-library JSON evaluation suite config loader and validator (`load_suite_json`, `parse_suite_mapping`).
- `agentbenchkit.cache` — standalone content-addressed JSON-only offline evaluation cache (`CACHE_SCHEMA_VERSION`, `JsonEvalCache`, `build_cache_key`) with atomic writes, optional TTL, and default secret redaction.
- `agentbenchkit.cli` — CLI entry point (`agentbenchkit` / `python -m agentbenchkit.cli`) exposing `--version`, `validate`, `run`, and `compare`.

## Supported Features

| Area | Status on `main` (`982d093`) | Module / Location & Notes |
| --- | --- | --- |
| Immutable evaluation contracts | Implemented (`#1`, PR `#8`) | `agentbenchkit.contracts` (also top-level `agentbenchkit`): `Task`, `ToolCall`, `TrajectoryEvent`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`, `RunStatus`, `SCHEMA_VERSION` |
| Output assertions | Implemented (`#2`, PR `#20`) | `agentbenchkit.evaluators` (and `.outputs`): `exact_match`, `contains_text`, `matches_regex`, `json_matches`, `OutputEvaluator` |
| Tool-call, policy & budget assertions | Implemented (`#2`, PR `#21`) | `agentbenchkit.evaluators` (and `.tools` / `.policies`): `tool_called`, `tool_order`, `forbid_tools`, `require_state_before_tool`, `max_tool_calls`, `max_latency_ms`, `max_total_tokens` |
| Offline evaluation runner | Implemented (`#3`, PR `#23`) | `agentbenchkit.runners` (core classes also top-level `agentbenchkit`): `EvalRunner`, `AgentAdapter`, `CallableAgentAdapter`, `EvaluatorFn` |
| Retry/backoff & bounded concurrency | Implemented (`#14`, PR `#30`; `#17`, PR `#31`) | `agentbenchkit.runners`: `RetryPolicy`, `compute_backoff_delay`, `EvalRunner.run_task_with_attempts`, `EvalRunner.run_suite(..., max_workers=...)` (plus `RETRYABLE_DEFAULT_STATUSES`, `should_retry_status` in `agentbenchkit.runners.retry`) |
| Secret redaction | Implemented (`#4`, PR `#9`) | `agentbenchkit.reporting` (and `.redaction`): `redact_secrets`, `is_sensitive_key`, `DEFAULT_SENSITIVE_KEYS`, `DEFAULT_REDACTION_REPLACEMENT` |
| JSON & Markdown reporters | Implemented (`#4`, PR `#24`) | `agentbenchkit.reporting` (and `.formatters`): `format_report_json`, `format_report_markdown` (redaction enabled by default) |
| Regression comparator | Implemented (`#13`, PR `#25`) | `agentbenchkit.reporting` (and `.compare`): `compare_reports`, `ReportDiff`, `format_diff_markdown` |
| Latency, token & cost metrics | Implemented (`#15`, PR `#26`) | `agentbenchkit.reporting` (and `.metrics`): `summarize_latency`, `summarize_tokens`, `estimate_cost`, `LatencySummary`, `TokenSummary`, `ModelPricing`, `CostEstimate` |
| JUnit XML & GitHub step summary | Implemented (`#16`, PR `#27`) | `agentbenchkit.reporting` (and `.junit`): `format_report_junit_xml`, `write_github_step_summary` |
| Report JSON loader | Implemented (`#6`, PR `#34`) | `agentbenchkit.reporting.io` (submodule import): `load_report_json`, `report_from_dict` |
| JSONL / OTel-shaped trace importer | Implemented (`#5`, PR `#22`) | `agentbenchkit.adapters`: `load_trace_jsonl`, `load_trace_records`, `event_from_mapping`, `TraceImportError` |
| JSON suite config loader | Implemented (`#19`, PR `#28`) | `agentbenchkit.config`: `load_suite_json`, `parse_suite_mapping`, `SuiteConfig`, `AssertionSpec`, `SuiteConfigError`, `SUPPORTED_ASSERTION_TYPES` |
| Content-addressed evaluation cache | Implemented (`#18`, PR `#29`) | `agentbenchkit.cache`: `CACHE_SCHEMA_VERSION`, `JsonEvalCache`, `build_cache_key` (standalone store; not yet auto-integrated into `EvalRunner`) |
| Public API re-exports | Implemented (PR `#32`) | Top-level `agentbenchkit`, `agentbenchkit.evaluators`, and `agentbenchkit.reporting` re-export packages with parity tests |
| Synthetic travel-booking fixture | Implemented (`#7`, PR `#10`) | `tests/fixtures/travel_booking/` and `examples/travel_booking_policy/README.md` |
| CLI (`--version`, `validate`, `run`, `compare`) | Implemented (`#6`, PR `#34`) | `agentbenchkit.cli` (`agentbenchkit` / `python -m agentbenchkit.cli`); exit codes `0` / `1` / `2` |
| Multi-turn contracts & trajectory rubrics | Planned | Not yet implemented on `main` |
| Broader synthetic benchmark fixtures | Planned | Travel-booking fixture completed in `#7`; additional suites open |
| PyPI distribution (`agent-bench-kit`) | Planned | Not yet published |

## Installation (Development)

AgentBenchKit is currently installed from source for development using [`uv`](https://docs.astral.sh/uv/) or `pip`:

```bash
git clone https://github.com/hmmmmubashir/AgentBenchKit.git
cd AgentBenchKit
uv sync --frozen --extra dev
```

Or install editable into a fresh virtual environment:

```bash
uv venv
uv pip install -e ".[dev]"
```

On Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

On Linux/macOS:

```bash
source .venv/bin/activate
```

*Planned distribution name on PyPI (not yet published): `agent-bench-kit`. Python import name: `agentbenchkit`. CLI command: `agentbenchkit`.*

## Quick Start (Offline Python API)

From the repository root (with your dev environment activated), run a complete offline evaluation against the synthetic travel-booking traces in `tests/fixtures/travel_booking/`:

```python
from pathlib import Path

from agentbenchkit import AgentRun, CallableAgentAdapter, EvalRunner, Task
from agentbenchkit.adapters import load_trace_jsonl
from agentbenchkit.evaluators import require_state_before_tool, tool_called
from agentbenchkit.reporting import format_report_markdown

fixture_dir = Path("tests/fixtures/travel_booking")
runs: dict[str, AgentRun] = {
    "defective": load_trace_jsonl(fixture_dir / "defective_run.jsonl", task_id="defective"),
    "corrected": load_trace_jsonl(fixture_dir / "corrected_run.jsonl", task_id="corrected"),
}
tasks = [
    Task(task_id="defective", prompt="Book a hotel within policy."),
    Task(task_id="corrected", prompt="Book a hotel within policy."),
]
runner = EvalRunner(
    CallableAgentAdapter(lambda task: runs[task.task_id]),
    evaluators=[
        tool_called("create_reservation", min_calls=1, max_calls=1),
        require_state_before_tool(
            "create_reservation",
            state_key="approval_state",
            allowed_values=("approved",),
            blocked_values=("pending", "denied"),
        ),
    ],
    suite_name="travel-booking-policy",
    clock=lambda: "2027-01-01T00:00:00+00:00",
)
report = runner.run_suite(tasks)
print(format_report_markdown(report))
```

Expected output:

```markdown
# travel-booking-policy

- **Schema version:** 1.0
- **Created at:** 2027-01-01T00:00:00+00:00

## Summary

| Total | Passed | Failed | Errors | Timeouts | Pass Rate |
| --- | --- | --- | --- | --- | --- |
| 2 | 1 | 1 | 0 | 0 | 50.0% |

## Results

| Task | Status | Passed | Assertions | Duration (ms) | Tokens |
| --- | --- | --- | --- | --- | --- |
| defective | completed | FAIL | 1/2 | 0.0 | - |
| corrected | completed | PASS | 2/2 | 0.0 | - |

## Details

### `defective` (completed)

- **Assertion `require_state_before_tool:create_reservation:approval_state`:** State policy violated for 'create_reservation' on 'approval_state' at event index 7 (blocked_state).
```

*(Duration values reflect local wall-clock execution time when `AgentRun.latency_ms` is unset in the trace.)*

See [`examples/travel_booking_policy/README.md`](examples/travel_booking_policy/README.md) for the standalone standard-library check and [`tests/fixtures/travel_booking/README.md`](tests/fixtures/travel_booking/README.md) for the fixture schema.

## Quick Start (CLI)

The `agentbenchkit` CLI (also invocable as `python -m agentbenchkit.cli`) provides offline validation, single-trace evaluation, and baseline/candidate regression comparison with CI-friendly exit codes (`0` pass/no regression, `1` eval failure/regression detected, `2` usage/I/O/JSON/schema error):

```bash
agentbenchkit --version
agentbenchkit validate tests/fixtures/travel_booking/corrected_run.jsonl
agentbenchkit run tests/fixtures/travel_booking/corrected_run.jsonl --format markdown
agentbenchkit compare baseline.json candidate.json --format markdown
```

Useful options:

- `validate <path>` — accepts `--kind {auto,suite,trace}` (default `auto` based on `.json` / `.jsonl`).
- `run <trace_path>` — accepts `--suite <suite.json>`, `--format {json,markdown,junit}`, `--output <path>`, and `--no-redact` (redaction is enabled by default). Evaluates assertions only when the imported run has `status == "completed"`.
- `compare <baseline.json> <candidate.json>` — accepts `--max-pass-rate-drop`, `--max-latency-increase-pct`, `--max-token-increase-pct`, `--format {json,markdown}`, and `--output <path>`.

Running `agentbenchkit validate tests/fixtures/travel_booking/corrected_run.jsonl` produces:

```text
Valid trace '00000000000000000000000000002002' (status=completed): 11 event(s), 3 tool call(s)
```

## Testing & Verification

Run the lockfile check, static checks, offline test suite, and build checks locally:

```bash
uv lock --check
ruff check .
ruff format --check .
mypy src tests
pytest -m "not live" --cov=agentbenchkit --cov-report=term-missing
python -m build
```

All CI validation runs deterministically offline without external model API keys.

## Limitations

- **Pre-alpha release status:** Version is `0.0.1.dev0`. The package is not yet published on PyPI, no GitHub release has been cut, and public APIs may evolve before `0.1.0`.
- **Single-trace offline CLI `run`:** `agentbenchkit run` evaluates one recorded JSONL trace file against optional assertions from a suite JSON file; it does not invoke live agent adapters, and `agentbenchkit validate` checks a single `.json` or `.jsonl` file.
- **Standalone cache store:** `agentbenchkit.cache.JsonEvalCache` is implemented as a standalone content-addressed JSON cache and is not yet automatically wired into `EvalRunner`.
- **Cooperative thread timeouts & concurrency safety:** Python cannot forcibly terminate a running thread. When a task exceeds its timeout, `EvalRunner` immediately returns `status="timeout"`, but the blocked worker thread continues until the adapter call returns on its own. Callers passing `max_workers > 1` to `EvalRunner.run_suite` are responsible for the thread safety of their adapter, evaluators, and `sleep_fn`.
- **Submodule-only helpers:** While top-level `agentbenchkit`, `agentbenchkit.evaluators`, and `agentbenchkit.reporting` re-export their primary APIs, `agentbenchkit.reporting.io` (`load_report_json`, `report_from_dict`) and `RETRYABLE_DEFAULT_STATUSES` / `should_retry_status` (`agentbenchkit.runners.retry`) are imported from their respective submodules.
- **Multi-turn contracts planned:** Multi-turn conversation evaluation contracts and trajectory scoring rubrics are planned future work and not yet implemented.
- **No live model or LLM-judge integrations in core:** Core dependencies remain empty (`dependencies = []`); AgentBenchKit evaluates normalized `AgentRun` records and imported traces offline.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening an issue or pull request.

Look for issues labeled `good first issue` or `help wanted` to get started.

## Security

Please report security vulnerabilities responsibly as described in [SECURITY.md](SECURITY.md).

## License

Licensed under the [Apache License 2.0](LICENSE).
