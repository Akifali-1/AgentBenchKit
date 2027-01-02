# CI Integration Guide

This guide shows how downstream repositories can run AgentBenchKit deterministically in GitHub Actions to validate evaluation suites and recorded JSONL traces, emit JUnit XML reports, and gate pull requests on regressions.

All examples target the CLI and Python API currently on `main` (`982d093`), require zero external network calls or API keys, and avoid unsafe workflow patterns such as `pull_request_target`.

## Available CLI Commands and Exit Codes

| Command | Purpose |
| --- | --- |
| `agentbenchkit validate <path> [--kind {auto,suite,trace}]` | Validate a suite JSON (`.json`) or offline trace JSONL (`.jsonl`) file. |
| `agentbenchkit run <trace_path> [--suite <suite.json>] [--format {json,markdown,junit}] [--output <file>] [--no-redact]` | Evaluate one recorded JSONL trace against optional suite assertions and render a report (redaction is enabled by default). |
| `agentbenchkit compare <baseline.json> <candidate.json> [--max-pass-rate-drop FLOAT] [--max-latency-increase-pct FLOAT] [--max-token-increase-pct FLOAT] [--format {json,markdown}] [--output <file>]` | Compare two canonical JSON evaluation reports and flag regressions. |

Exit codes are consistent across all subcommands:

- `0`: success, validation passed, all evaluations passed, or no regression detected.
- `1`: evaluation failure or regression detected.
- `2`: usage, I/O, JSON, or schema validation error.

> **Note on current `main` scope:** `agentbenchkit run` evaluates a single JSONL trace file per invocation (directory batch mode is not yet part of `main`), and there is no `--github-step-summary` CLI flag on `main`. To append Markdown to `GITHUB_STEP_SUMMARY`, use the Python helper shown in [GitHub Actions Job Summary](#github-actions-job-summary).

## Minimal Offline Evaluation Workflow

Save this as `.github/workflows/agent-eval.yml` in a downstream repository. The example pins official actions to the commit SHAs used in this repository's CI; update them regularly (for example via Dependabot).

```yaml
name: Agent Evaluation

on:
  push:
    branches: ["main"]
  pull_request:
    branches: ["main"]

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  evaluate-traces:
    name: evaluate-traces
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Checkout repository
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - name: Set up Python
        uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.12"

      - name: Install AgentBenchKit
        run: python -m pip install --upgrade agent-bench-kit

      - name: Validate suite and trace files
        run: |
          agentbenchkit validate examples/multi_agent_handoff/suite.json
          agentbenchkit validate tests/fixtures/multi_agent_handoff/valid_handoff.jsonl

      - name: Run deterministic evaluation (JSON report)
        run: |
          agentbenchkit run tests/fixtures/multi_agent_handoff/valid_handoff.jsonl \
            --suite examples/multi_agent_handoff/suite.json \
            --format json \
            --output reports/candidate.json

      - name: Emit JUnit XML for CI reporting
        if: always()
        run: |
          agentbenchkit run tests/fixtures/multi_agent_handoff/valid_handoff.jsonl \
            --suite examples/multi_agent_handoff/suite.json \
            --format junit \
            --output reports/junit.xml

      - name: Upload evaluation artifacts
        if: always()
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: agentbenchkit-reports
          path: reports/
          retention-days: 14
```

Replace the example paths with your own suite JSON and recorded JSONL trace paths. When installing from a specific Git commit before the first PyPI release, pin a full commit SHA (or vendor a built wheel) rather than a floating branch name.

## Regression Gate Against a Baseline Report

Store a committed baseline report (or fetch the latest artifact from `main`) and run `agentbenchkit compare` on pull requests:

```yaml
      - name: Compare candidate against baseline
        run: |
          agentbenchkit compare baselines/handoff_baseline.json reports/candidate.json \
            --max-pass-rate-drop 0.0 \
            --max-latency-increase-pct 15.0 \
            --max-token-increase-pct 10.0 \
            --format markdown \
            --output reports/diff.md
```

`compare` exits with code `1` if:

- any task that passed in the baseline fails, errors, or times out in the candidate report (catching swap regressions even when aggregate pass rate stays flat);
- the aggregate pass rate drops by more than `--max-pass-rate-drop`; or
- average latency or total token usage exceeds `--max-latency-increase-pct` or `--max-token-increase-pct` (when both reports contain those measurements).

Keep redaction enabled (the default) when uploading CI reports as artifacts. Only pass `--no-redact` in tightly controlled local debugging environments where traces are known to be synthetic.

## GitHub Actions Job Summary

On `main`, `GITHUB_STEP_SUMMARY` writing is exposed through the Python API (`agentbenchkit.reporting.junit.write_github_step_summary`, also re-exported from `agentbenchkit.reporting`). You can append either a rendered evaluation report or a comparison diff in a workflow step:

```python
from pathlib import Path

from agentbenchkit.reporting import (
    format_report_markdown,
    write_github_step_summary,
)
from agentbenchkit.reporting.io import load_report_json

report = load_report_json(Path("reports/candidate.json"))
markdown = format_report_markdown(report)
write_github_step_summary(markdown)
```

For a regression diff produced by `agentbenchkit compare --format markdown --output reports/diff.md`:

```python
from pathlib import Path

from agentbenchkit.reporting import write_github_step_summary

diff_markdown = Path("reports/diff.md").read_text(encoding="utf-8")
write_github_step_summary(diff_markdown)
```

If `GITHUB_STEP_SUMMARY` is unset or blank, `write_github_step_summary` raises `ValueError`. Pass `summary_path=...` when testing locally outside GitHub Actions.

## Security Checklist for Downstream Workflows

- Use `permissions: contents: read` unless a separate job explicitly needs additional scope.
- Set `persist-credentials: false` on `actions/checkout`.
- Prefer `on: pull_request` over `pull_request_target` when evaluating untrusted pull requests.
- Keep secret redaction enabled by default (do not pass `--no-redact` in CI).
- Commit only synthetic or sanitized JSONL fixtures to version control.

## Worked Offline Examples

- [Travel-Booking Policy Example](../examples/travel_booking_policy/README.md) with runnable [`suite.json`](../examples/travel_booking_policy/suite.json)
- [Multi-Agent Handoff Example](../examples/multi_agent_handoff/README.md) with runnable [`suite.json`](../examples/multi_agent_handoff/suite.json)
