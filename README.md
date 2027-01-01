# AgentBenchKit

[![CI](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/ci.yml)
[![CodeQL](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml/badge.svg)](https://github.com/hmmmmubashir/AgentBenchKit/actions/workflows/scorecard.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

A lightweight, deterministic evaluation and regression testing toolkit for AI agents, tool calls, and execution trajectories — designed to run offline in CI without requiring an LLM judge.

> **Project status:** Pre-alpha scaffold (`0.0.1.dev0`). Core evaluation contracts, assertion engines, runners, reporters, CLI subcommands, and trace adapters are planned and tracked on the [public roadmap](docs/roadmap.md) and in [GitHub Issues](https://github.com/hmmmmubashir/AgentBenchKit/issues). This repository is **not yet published on PyPI**.

## What AgentBenchKit Aims to Solve

Testing multi-step AI agents in pull-request CI is often slow, expensive, and non-deterministic when every check depends on live model APIs or LLM-as-a-judge scoring. AgentBenchKit focuses on the deterministic layer:

- **Typed evaluation contracts** for tasks, tool calls, trajectory events, agent runs, and reports.
- **Deterministic assertions** covering output matching, tool-call arguments, call ordering, and forbidden-action policy rules.
- **Offline regression testing** comparing baseline and candidate evaluation reports with CI-friendly exit codes.
- **Framework-independent trace import** via normalized JSONL and optional OpenTelemetry-shaped span events.

## Architecture Overview

See [docs/architecture.md](docs/architecture.md) for the planned module boundaries. The package follows a zero-runtime-dependency, standard-library-first `src/` layout targeting Python 3.11+:

- `agentbenchkit.contracts` *(planned — v0.1.0)* — immutable typed data models and validation.
- `agentbenchkit.evaluators` *(planned — v0.1.0)* — deterministic output, tool-call, and policy assertions.
- `agentbenchkit.runners` *(planned — v0.1.0)* — offline task runner, mock agent adapters, timeouts, and error capture.
- `agentbenchkit.reporting` *(planned — v0.1.0)* — structured JSON/Markdown report formatters and secret redaction.
- `agentbenchkit.adapters` *(planned — v0.2.0)* — JSONL and optional OpenTelemetry/schema-level trace importers.
- `agentbenchkit.cli` *(stub)* — CLI entry point (`agentbenchkit`), currently exposing `--version`.

## Installation (Development)

AgentBenchKit is currently installed from source for development using [`uv`](https://docs.astral.sh/uv/) or `pip`:

```bash
git clone https://github.com/hmmmmubashir/AgentBenchKit.git
cd AgentBenchKit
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

## Quick Start (Current Scaffold)

Verify the installed package and CLI entry point:

```bash
agentbenchkit --version
```

Expected output:

```text
agentbenchkit 0.0.1.dev0
```

## Supported Features & Limitations

**Available today (`0.0.1.dev0`):**

- Installable Python 3.11+ package (`agent-bench-kit` / import `agentbenchkit`) with `py.typed` marker.
- Minimal `agentbenchkit --version` CLI entry point.
- Configured Ruff, strict mypy, pytest, pytest-cov, package build checks, CodeQL, Dependency Review, and OpenSSF Scorecard workflows.

**Not yet implemented (tracked in [docs/roadmap.md](docs/roadmap.md)):**

- Evaluation contracts, assertion engines, runners, report formatters, CLI `run`/`validate`/`compare` commands, baseline regression diffing, and trace adapters.

## Testing & Verification

Run the offline test suite and static checks locally:

```bash
ruff check .
ruff format --check .
mypy src tests
pytest -m "not live" --cov=agentbenchkit --cov-report=term-missing
python -m build
```

All CI validation runs deterministically offline without external model API keys.

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening an issue or pull request.

Look for issues labeled `good first issue` or `help wanted` to get started.

## Security

Please report security vulnerabilities responsibly as described in [SECURITY.md](SECURITY.md).

## License

Licensed under the [Apache License 2.0](LICENSE).
