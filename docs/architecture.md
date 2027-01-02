# Architecture Overview

AgentBenchKit is designed as a lightweight, deterministic, offline-first toolkit for evaluating AI agents, tool calls, and execution trajectories.

## Design Goals

1. **Deterministic & offline by default:** CI checks and regression tests run without live model APIs, network access, or LLM-as-a-judge calls.
2. **Standard-library-first core:** Runtime dependencies remain at zero for the core package (`agent-bench-kit`, import `agentbenchkit`, not yet published on PyPI), adding optional extras only when justified.
3. **Clear separation of concerns:** Data contracts, assertions, execution, trace import, suite configuration, reporting, and CLI live in dedicated modules with strict typing (`mypy --strict`).
4. **Fail-closed safety:** Redact sensitive fields by default in reporters, fail closed when required telemetry or policy state is missing, and reject unknown suite config keys so typos surface immediately.

## Module Layout

State on `main` (`982d093`, version `0.0.1.dev0`):

```text
src/agentbenchkit/
  __init__.py                # __version__ plus core contract and runner re-exports
  py.typed                   # PEP 561 typing marker
  cli.py                     # CLI entry point (`agentbenchkit`; --version, validate, run, compare)
  contracts/
    __init__.py              # Public contract exports
    models.py                # Immutable Task, ToolCall, TrajectoryEvent, AgentRun, AssertionResult, EvalResult, EvalReport
  evaluators/
    __init__.py              # Re-exports full public API from outputs, tools, and policies
    outputs.py               # Output matchers (exact_match, contains_text, matches_regex, json_matches, OutputEvaluator)
    tools.py                 # Tool-call assertions (tool_called, tool_order)
    policies.py              # Policy & budget assertions (forbid_tools, require_state_before_tool, max_*)
  runners/
    __init__.py              # Re-exports runner classes, EvaluatorFn, RetryPolicy, compute_backoff_delay
    runner.py                # Offline EvalRunner (timeouts, error capture, retries, max_workers concurrency), AgentAdapter, CallableAgentAdapter
    retry.py                 # RetryPolicy, RETRYABLE_DEFAULT_STATUSES, compute_backoff_delay, should_retry_status
  reporting/
    __init__.py              # Re-exports full public API from redaction, formatters, compare, metrics, and junit
    redaction.py             # Recursive secret redaction (redact_secrets, is_sensitive_key)
    formatters.py            # Canonical JSON and Markdown report formatters (redaction on by default)
    compare.py               # Baseline vs candidate ReportDiff regression comparator
    metrics.py               # Latency percentiles (p50/p95), token summaries, offline cost estimation
    junit.py                 # JUnit XML reporter and GitHub Actions step summary writer
    io.py                    # Canonical JSON report deserialization (load_report_json, report_from_dict; submodule import)
  adapters/
    __init__.py              # Public trace-importer exports
    trace_importer.py        # Generic JSONL and OpenTelemetry-shaped trace importer
  config/
    __init__.py              # Public config-loader exports
    loader.py                # Standard-library JSON suite config loader and schema validator
  cache/
    __init__.py              # Public evaluation-cache exports
    store.py                 # Standalone content-addressed JSON-only JsonEvalCache and build_cache_key
```

## Package Export Boundaries

On `main` (`982d093`):

- `agentbenchkit` exports `__version__`, `SCHEMA_VERSION`, `RunStatus`, `ToolCall`, `TrajectoryEvent`, `Task`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`, `AgentAdapter`, `CallableAgentAdapter`, and `EvalRunner`.
- `agentbenchkit.contracts`, `agentbenchkit.adapters`, `agentbenchkit.config`, and `agentbenchkit.cache` re-export their full public APIs from `__init__.py`.
- `agentbenchkit.evaluators` re-exports the full public API from `outputs.py`, `tools.py`, and `policies.py`.
- `agentbenchkit.runners` re-exports `AgentAdapter`, `CallableAgentAdapter`, `EvalRunner`, `EvaluatorFn`, `RetryPolicy`, and `compute_backoff_delay`; `RETRYABLE_DEFAULT_STATUSES` and `should_retry_status` are imported from `agentbenchkit.runners.retry`.
- `agentbenchkit.reporting` re-exports the full public API from `redaction.py`, `formatters.py`, `compare.py`, `metrics.py`, and `junit.py`; `load_report_json` and `report_from_dict` are imported from `agentbenchkit.reporting.io`.

*Note:* `agentbenchkit.cache.JsonEvalCache` is currently a standalone store and is not yet automatically integrated into `EvalRunner`.

## Interoperability Boundary

AgentBenchKit evaluates normalized run/trajectory records produced by any agent implementation or exported from observability tools (including optional schema-level compatibility with OpenTelemetry GenAI attributes and SpanTrace's documented JSON event contract). No third-party observability server, database, or UI stack is required to use AgentBenchKit.
