# Roadmap

This roadmap tracks maintainer-planned milestones for AgentBenchKit relative to `main` (`a9b77e1`, version `0.0.1.dev0`). Priorities may evolve based on technical findings and community feedback.

## v0.1.0 — Core Contracts & Deterministic Engine

- [x] Immutable typed evaluation contracts (`Task`, `ToolCall`, `TrajectoryEvent`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`) with strict validation (`#1`, PR `#8`).
- [x] Deterministic assertion engine for output matching (`#2`, PR `#20`), tool-call correctness, argument matching, call ordering, forbidden-action policies, and latency/token/tool budgets (`#2`, PR `#21`).
- [x] Offline evaluation runner with mock agent adapter protocol, cross-platform per-task timeouts, and structured exception capture (`#3`, PR `#23`).
- [x] Recursive secret redaction utility (`#4`, PR `#9`) and structured JSON and Markdown report formatters with redaction enabled by default (`#4`, PR `#24`).
- [x] Worked offline quickstart example and synthetic travel-booking policy-evaluation fixture (`#7`, PR `#10`).
- [x] Committed `uv.lock` and hardened CI workflow installs (`#11`, PR `#12`).

## v0.2.0 — CLI, Regression Baselines & Trace Adapters

- [ ] CLI commands (`run`, `validate`, `compare`) with CI-friendly exit codes (`#6`).
- [x] Baseline vs candidate report comparison and regression detection for pass-rate drops, newly failing tasks, and latency/token regressions (`#13`, PR `#25`).
- [x] Generic JSONL and OpenTelemetry-shaped trace importer with zero hard dependencies (`#5`, PR `#22`).
- [x] Standard-library JSON evaluation suite config loader and validator (`#19`, PR `#28`).

## v0.3.0 — Reliability, Scale & Cost Tracking

- [ ] Configurable retry/backoff policies and bounded concurrent execution (`#14`).
- [ ] Content-addressed deterministic evaluation caching (`#18`).
- [x] Token usage, latency percentiles (p50/p95), and pluggable offline cost estimation tables (`#15`, PR `#26`).
- [ ] Multi-turn conversation evaluation contracts and trajectory scoring rubrics (`#17`).

## v0.4.0 — Ecosystem & Release Readiness

- [x] JUnit XML reporter and GitHub Actions job-summary formatter (`#16`, PR `#27`).
- [ ] Broader curated synthetic benchmark fixture suites *(travel-booking fixture completed in `#7` / PR `#10`)*.
- [ ] Documentation polish, API stability review, and first PyPI release (`agent-bench-kit`).

## Issue Status Snapshot

- **Completed on `main`:** `#1`, `#2`, `#3`, `#4`, `#5`, `#7`, `#11`, `#13`, `#15`, `#16`, `#19` (via PRs `#8`, `#9`, `#10`, `#12`, `#20`–`#28`).
- **Open / remaining:** `#6` (CLI subcommands), `#14` (retry/backoff & bounded concurrency), `#17` (multi-turn evaluation contracts & trajectory scoring rubrics), `#18` (content-addressed evaluation cache).
