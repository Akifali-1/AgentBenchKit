# Architecture Overview

AgentBenchKit is designed as a lightweight, deterministic, offline-first toolkit for evaluating AI agents, tool calls, and execution trajectories.

## Design Goals

1. **Deterministic & offline by default:** CI checks and regression tests must run without live model APIs, network access, or LLM-as-a-judge calls.
2. **Standard-library-first core:** Keep runtime dependencies at zero for the core package (`agent-bench-kit`, import `agentbenchkit`), adding optional extras only when justified.
3. **Clear separation of concerns:** Data contracts, assertions, execution, trace import, reporting, and CLI live in dedicated modules with strict typing.
4. **Fail-closed safety:** Redact sensitive fields in reports and never silently treat missing evidence as passing.

## Planned Module Layout

```text
src/agentbenchkit/
  __init__.py          # Public package exports & version
  cli.py               # CLI entry point (`agentbenchkit`)
  contracts/           # [v0.1.0] Immutable Task, ToolCall, TrajectoryEvent, AgentRun, EvalReport models
  evaluators/          # [v0.1.0] Deterministic output, tool-call, sequence, and policy assertions
  runners/             # [v0.1.0] Offline runner, mock agent adapter protocol, timeouts, error capture
  reporting/           # [v0.1.0] JSON / Markdown / JUnit formatters and secret redaction helpers
  adapters/            # [v0.2.0] JSONL and optional OpenTelemetry-shaped trace importers
```

## Interoperability Boundary

AgentBenchKit evaluates normalized run/trajectory records produced by any agent implementation or exported from observability tools (including optional schema-level compatibility with OpenTelemetry GenAI attributes and SpanTrace's documented JSON event contract). No third-party observability server, database, or UI stack is required to use AgentBenchKit.
