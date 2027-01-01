# Architecture Overview

AgentBenchKit is designed as a lightweight, deterministic, offline-first toolkit for evaluating AI agents, tool calls, and execution trajectories.

## Design Goals

1. **Deterministic & offline by default:** CI checks and regression tests run without live model APIs, network access, or LLM-as-a-judge calls.
2. **Standard-library-first core:** Runtime dependencies remain at zero for the core package (`agent-bench-kit`, import `agentbenchkit`), adding optional extras only when justified.
3. **Clear separation of concerns:** Data contracts, assertions, execution, trace import, suite configuration, reporting, and CLI live in dedicated modules with strict typing (`mypy --strict`).
4. **Fail-closed safety:** Redact sensitive fields by default in reporters, fail closed when required telemetry or policy state is missing, and reject unknown suite config keys so typos surface immediately.

## Module Layout

State on `main` (`a9b77e1`, version `0.0.1.dev0`):

```text
src/agentbenchkit/
  __init__.py                # Package version (__version__)
  py.typed                   # PEP 561 typing marker
  cli.py                     # CLI entry point (`agentbenchkit`; --version stub, subcommands planned in #6)
  contracts/
    __init__.py              # Public contract exports
    models.py                # Immutable Task, ToolCall, TrajectoryEvent, AgentRun, AssertionResult, EvalResult, EvalReport
  evaluators/
    __init__.py              # Re-exports output assertions only
    outputs.py               # Output matchers (exact_match, contains_text, matches_regex, json_matches)
    tools.py                 # Tool-call assertions (tool_called, tool_order)
    policies.py              # Policy & budget assertions (forbid_tools, require_state_before_tool, max_*)
  runners/
    __init__.py              # Public runner exports
    runner.py                # Sequential offline EvalRunner, AgentAdapter, CallableAgentAdapter, timeouts, error capture
  reporting/
    __init__.py              # Re-exports redaction helpers only
    redaction.py             # Recursive secret redaction (redact_secrets, is_sensitive_key)
    formatters.py            # Canonical JSON and Markdown report formatters (redaction on by default)
    compare.py               # Baseline vs candidate ReportDiff regression comparator
    metrics.py               # Latency percentiles (p50/p95), token summaries, offline cost estimation
    junit.py                 # JUnit XML reporter and GitHub Actions step summary writer
  adapters/
    __init__.py              # Public trace-importer exports
    trace_importer.py        # Generic JSONL and OpenTelemetry-shaped trace importer
  config/
    __init__.py              # Public config-loader exports
    loader.py                # Standard-library JSON suite config loader and schema validator
  cache/                     # [Planned — #18] Content-addressed deterministic evaluation caching
```

## Package Export Boundaries

On `main` (`a9b77e1`):

- `agentbenchkit` exports only `__version__`.
- `agentbenchkit.contracts`, `agentbenchkit.runners`, `agentbenchkit.adapters`, and `agentbenchkit.config` re-export their full public APIs from `__init__.py`.
- `agentbenchkit.evaluators` re-exports output assertions from `outputs.py`; import tool and policy/budget assertions from `agentbenchkit.evaluators.tools` and `agentbenchkit.evaluators.policies`.
- `agentbenchkit.reporting` re-exports secret redaction helpers from `redaction.py`; import formatters, comparator, metrics, and JUnit/step-summary helpers from `agentbenchkit.reporting.formatters`, `agentbenchkit.reporting.compare`, `agentbenchkit.reporting.metrics`, and `agentbenchkit.reporting.junit`.

## Interoperability Boundary

AgentBenchKit evaluates normalized run/trajectory records produced by any agent implementation or exported from observability tools (including optional schema-level compatibility with OpenTelemetry GenAI attributes and SpanTrace's documented JSON event contract). No third-party observability server, database, or UI stack is required to use AgentBenchKit.
