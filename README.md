# AgentBenchKit

[![CI](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml)
[![CodeQL](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

A lightweight, deterministic evaluation and regression testing toolkit for AI agents, tool calls, and execution trajectories — designed to run offline in CI without requiring an LLM judge.

> **Project status:** Pre-alpha (`0.0.1.dev0`, `main` at `a9b77e1`). Core Python modules for contracts, deterministic evaluators, offline runner, secret redaction, report formatters, regression comparison, metrics, JSONL trace import, and JSON suite config loading are **implemented on `main`**. CLI subcommands (`validate`, `run`, `compare`), retry/concurrency, multi-turn contracts, evaluation caching, and the first PyPI release remain **planned/open** (see [docs/roadmap.md](docs/roadmap.md)). This package is **not yet published on PyPI** and has **no GitHub release yet**.

## What AgentBenchKit Solves

Testing multi-step AI agents in pull-request CI is often slow, expensive, and non-deterministic when every check depends on live model APIs or LLM-as-a-judge scoring. AgentBenchKit focuses on the deterministic layer:

- **Typed evaluation contracts** for tasks, tool calls, trajectory events, agent runs, assertions, and reports.
- **Deterministic assertions** covering output matching, tool-call counts/arguments/ordering, trajectory state policies, and latency/token/tool budgets.
- **Offline regression testing** comparing baseline and candidate evaluation reports to detect pass-rate drops, newly failing tasks, and latency/token regressions.
- **Framework-independent trace import** via normalized JSONL and optional OpenTelemetry-shaped span records.
- **Fail-closed reporting** with secret redaction enabled by default across JSON, Markdown, and JUnit XML outputs.

## Architecture Overview

See [docs/architecture.md](docs/architecture.md) for the full module layout and export boundaries. The package follows a zero-runtime-dependency, standard-library-first `src/` layout targeting Python 3.11+:

- `agentbenchkit.contracts` — immutable typed data models and schema validation (`SCHEMA_VERSION = "1.0"`).
- `agentbenchkit.evaluators` — deterministic output matchers (`exact_match`, `contains_text`, `matches_regex`, `json_matches`), plus submodules `agentbenchkit.evaluators.tools` (`tool_called`, `tool_order`) and `agentbenchkit.evaluators.policies` (`forbid_tools`, `require_state_before_tool`, `max_tool_calls`, `max_latency_ms`, `max_total_tokens`).
- `agentbenchkit.runners` — sequential offline runner, `AgentAdapter` protocol, `CallableAgentAdapter`, cross-platform thread-based timeouts, and structured error capture.
- `agentbenchkit.reporting` — recursive secret redaction (`redact_secrets`, `is_sensitive_key`), plus submodules `formatters` (JSON/Markdown), `compare` (regression diffing), `metrics` (latency, tokens, offline cost), and `junit` (JUnit XML & GitHub step summary).
- `agentbenchkit.adapters` — JSONL and OpenTelemetry-shaped trace importer (`load_trace_jsonl`, `load_trace_records`, `event_from_mapping`).
- `agentbenchkit.config` — standard-library JSON evaluation suite config loader and validator (`load_suite_json`, `parse_suite_mapping`).
- `agentbenchkit.cli` *(stub)* — CLI entry point (`agentbenchkit`), currently exposing only `--version`.
- `agentbenchkit.cache` *(planned — `#18`)* — content-addressed deterministic evaluation caching.

## Supported Features

| Area | Status on `main` (`a9b77e1`) | Module / Location & Notes |
| --- | --- | --- |
| Immutable evaluation contracts | Implemented (`#1`, PR `#8`) | `agentbenchkit.contracts`: `Task`, `ToolCall`, `TrajectoryEvent`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`, `RunStatus`, `SCHEMA_VERSION` |
| Output assertions | Implemented (`#2`, PR `#20`) | `agentbenchkit.evaluators`: `exact_match`, `contains_text`, `matches_regex`, `json_matches` |
| Tool-call, policy & budget assertions | Implemented (`#2`, PR `#21`) | `agentbenchkit.evaluators.tools` (`tool_called`, `tool_order`), `agentbenchkit.evaluators.policies` (`forbid_tools`, `require_state_before_tool`, `max_tool_calls`, `max_latency_ms`, `max_total_tokens`) |
| Offline evaluation runner | Implemented (`#3`, PR `#23`) | `agentbenchkit.runners`: `EvalRunner`, `AgentAdapter`, `CallableAgentAdapter`, `EvaluatorFn` |
| Secret redaction | Implemented (`#4`, PR `#9`) | `agentbenchkit.reporting`: `redact_secrets`, `is_sensitive_key`, `DEFAULT_SENSITIVE_KEYS`, `DEFAULT_REDACTION_REPLACEMENT` |
| JSON & Markdown reporters | Implemented (`#4`, PR `#24`) | `agentbenchkit.reporting.formatters`: `format_report_json`, `format_report_markdown` (redaction enabled by default) |
| Regression comparator | Implemented (`#13`, PR `#25`) | `agentbenchkit.reporting.compare`: `compare_reports`, `ReportDiff`, `format_diff_markdown` |
| Latency, token & cost metrics | Implemented (`#15`, PR `#26`) | `agentbenchkit.reporting.metrics`: `summarize_latency`, `summarize_tokens`, `estimate_cost`, `ModelPricing` |
| JUnit XML & GitHub step summary | Implemented (`#16`, PR `#27`) | `agentbenchkit.reporting.junit`: `format_report_junit_xml`, `write_github_step_summary` |
| JSONL / OTel-shaped trace importer | Implemented (`#5`, PR `#22`) | `agentbenchkit.adapters`: `load_trace_jsonl`, `load_trace_records`, `event_from_mapping`, `TraceImportError` |
| JSON suite config loader | Implemented (`#19`, PR `#28`) | `agentbenchkit.config`: `load_suite_json`, `parse_suite_mapping`, `SuiteConfig`, `AssertionSpec`, `SuiteConfigError` |
| Synthetic travel-booking fixture | Implemented (`#7`, PR `#10`) | `tests/fixtures/travel_booking/` and `examples/travel_booking_policy/README.md` |
| CLI `--version` entry point | Implemented (stub) | `agentbenchkit.cli` (`agentbenchkit --version`) |
| CLI subcommands (`validate`, `run`, `compare`) | Planned (`#6`) | Not yet implemented on `main` |
| Retry/backoff & bounded concurrency | Planned (`#14`) | Not yet implemented on `main` |
| Multi-turn contracts & trajectory rubrics | Planned (`#17`) | Not yet implemented on `main` |
| Evaluation caching (`cache/`) | Planned (`#18`) | Not yet implemented on `main` |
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

from agentbenchkit.adapters import load_trace_jsonl
from agentbenchkit.contracts import AgentRun, Task
from agentbenchkit.evaluators.policies import require_state_before_tool
from agentbenchkit.evaluators.tools import tool_called
from agentbenchkit.reporting.formatters import format_report_markdown
from agentbenchkit.runners import CallableAgentAdapter, EvalRunner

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

You can also verify the installed CLI entry point stub:

```bash
agentbenchkit --version
```

Expected output:

```text
agentbenchkit 0.0.1.dev0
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
- **CLI stub only:** `agentbenchkit` currently supports only `--version`. The `validate`, `run`, and `compare` subcommands are tracked in `#6`.
- **Sequential runner without retries or caching:** `EvalRunner` executes tasks sequentially; configurable retry/backoff, bounded concurrency (`#14`), multi-turn evaluation contracts (`#17`), and content-addressed caching (`#18`) are not yet implemented.
- **Cooperative thread timeouts:** Python cannot forcibly terminate a running thread. When a task exceeds its timeout, `EvalRunner` immediately returns `status="timeout"`, but the blocked worker thread continues until the adapter call returns on its own.
- **Submodule imports:** On `main`, `tool_called`/`tool_order`, policy/budget assertions, `formatters`, `compare`, `metrics`, and `junit` are imported from their respective submodules rather than top-level `agentbenchkit`.
- **No live model or LLM-judge integrations in core:** Core dependencies remain empty (`dependencies = []`); AgentBenchKit evaluates normalized `AgentRun` records and imported traces offline.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening an issue or pull request.

Look for issues labeled `good first issue` or `help wanted` to get started.

## Security

Please report security vulnerabilities responsibly as described in [SECURITY.md](SECURITY.md).

## License

Licensed under the [Apache License 2.0](LICENSE).
