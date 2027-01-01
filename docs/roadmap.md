# Roadmap

This roadmap tracks maintainer-planned milestones for AgentBenchKit. Priorities may evolve based on technical findings and community feedback.

## v0.1.0 — Core Contracts & Deterministic Engine

- [ ] Immutable typed evaluation contracts (`Task`, `ToolCall`, `TrajectoryEvent`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`) with strict validation.
- [ ] Deterministic assertion engine for output matching, tool-call correctness, argument matching, call ordering, and forbidden-action policy checks.
- [ ] Offline evaluation runner with mock agent adapter protocol, per-task timeouts, and structured exception capture.
- [ ] Structured JSON and Markdown report formatters with secret redaction helper.
- [ ] Worked offline quickstart example and synthetic travel-booking policy-evaluation fixture.

## v0.2.0 — CLI, Regression Baselines & Trace Adapters

- [ ] CLI commands (`run`, `validate`, `compare`) with CI-friendly exit codes.
- [ ] Baseline vs candidate report comparison and regression detection (pass-rate drops, new failures, latency/token regressions).
- [ ] Generic JSONL and OpenTelemetry-shaped trace importer (optional schema-level compatibility with documented SpanTrace event fields, zero hard dependency).

## v0.3.0 — Reliability, Scale & Cost Tracking

- [ ] Configurable retry/backoff policies and bounded concurrent execution.
- [ ] Content-addressed deterministic evaluation caching.
- [ ] Token usage, latency percentiles (p50/p95), and pluggable offline cost estimation tables.
- [ ] Multi-turn conversation evaluation contracts and trajectory scoring rubrics.

## v0.4.0 — Ecosystem & Release Readiness

- [ ] JUnit XML reporter and GitHub Actions job-summary formatter.
- [ ] Curated synthetic benchmark fixture suites.
- [ ] Documentation polish, API stability review, and first PyPI release (`agent-bench-kit`).
