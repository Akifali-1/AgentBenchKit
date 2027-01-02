# Roadmap

This roadmap tracks maintainer-planned milestones for AgentBenchKit relative to `main` (`982d093`, version `0.0.1.dev0`). Priorities may evolve based on technical findings and community feedback.

## v0.1.0 — Core Contracts & Deterministic Engine

- [x] Immutable typed evaluation contracts (`Task`, `ToolCall`, `TrajectoryEvent`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`) with strict validation (`#1`, PR `#8`).
- [x] Deterministic assertion engine for output matching (`#2`, PR `#20`), tool-call correctness, argument matching, call ordering, forbidden-action policies, and latency/token/tool budgets (`#2`, PR `#21`).
- [x] Offline evaluation runner with mock agent adapter protocol, cross-platform per-task timeouts, and structured exception capture (`#3`, PR `#23`).
- [x] Recursive secret redaction utility (`#4`, PR `#9`) and structured JSON and Markdown report formatters with redaction enabled by default (`#4`, PR `#24`).
- [x] Worked offline quickstart example and synthetic travel-booking policy-evaluation fixture (`#7`, PR `#10`).
- [x] Committed `uv.lock` and hardened CI workflow installs (`#11`, PR `#12`).
- [x] Public API re-exports across top-level `agentbenchkit`, `agentbenchkit.evaluators`, and `agentbenchkit.reporting` (PR `#32`).

## v0.2.0 — CLI, Regression Baselines & Trace Adapters

- [x] CLI commands (`validate`, `run`, `compare`) with CI-friendly exit codes (`0`/`1`/`2`) and canonical JSON report loader `agentbenchkit.reporting.io` (`#6`, PR `#34`).
- [x] Baseline vs candidate report comparison and regression detection for pass-rate drops, newly failing tasks, and latency/token regressions (`#13`, PR `#25`).
- [x] Generic JSONL and OpenTelemetry-shaped trace importer with zero hard dependencies (`#5`, PR `#22`).
- [x] Standard-library JSON evaluation suite config loader and validator (`#19`, PR `#28`).

## v0.3.0 — Reliability, Scale & Cost Tracking

- [x] Configurable retry/backoff policies (`#14`, PR `#30`) and bounded concurrent execution (`#17`, PR `#31`).
- [x] Content-addressed deterministic evaluation caching (`#18`, PR `#29`) — standalone `JsonEvalCache` store *(automatic runner integration remains optional follow-up)*.
- [x] Token usage, latency percentiles (p50/p95), and pluggable offline cost estimation tables (`#15`, PR `#26`).
- [ ] Multi-turn conversation evaluation contracts and trajectory scoring rubrics *(planned future work)*.

## v0.4.0 — Ecosystem & Release Readiness

- [x] JUnit XML reporter and GitHub Actions job-summary formatter (`#16`, PR `#27`).
- [ ] Broader curated synthetic benchmark fixture suites *(travel-booking fixture completed in `#7` / PR `#10`)*.
- [ ] Documentation polish, API stability review, and first PyPI release (`agent-bench-kit` — **not yet published**).

## Issue Status Snapshot

- **Completed on `main`:** `#1`–`#7`, `#11`, `#13`–`#19` (all 15 initial backlog issues closed via PRs `#8`, `#9`, `#10`, `#12`, `#20`–`#34`).
- **Open / remaining:** none of the initial 15 issues remain open (multi-turn evaluation contracts, broader synthetic fixture suites, and first PyPI release are planned future work).
