# Changelog

All notable changes to AgentBenchKit will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Initial repository foundation under Apache-2.0 license (`0.0.1.dev0`).
- Standard-library-first Python 3.11+ package scaffold (`agent-bench-kit` / `agentbenchkit`) with `py.typed` marker and minimal `--version` CLI stub.
- Tooling configuration for Ruff, strict mypy, pytest, pytest-cov, Hatchling builds, and pre-commit.
- Governance, community, security, and contributor templates (`CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `SUPPORT.md`, issue/PR templates, `CODEOWNERS`).
- Least-privilege, SHA-pinned GitHub Actions workflows for CI, CodeQL, OpenSSF Scorecard, and Dependency Review.
- Dependabot and CodeRabbit configuration files.
- Architecture overview and v0.1.0–v0.4.0 roadmap documentation.
- Core immutable evaluation contracts (`SCHEMA_VERSION`, `RunStatus`, `ToolCall`, `TrajectoryEvent`, `Task`, `AgentRun`, `AssertionResult`, `EvalResult`, `EvalReport`) in `agentbenchkit.contracts` (`#8`).
- Recursive secret redaction utility (`redact_secrets`, `is_sensitive_key`, `DEFAULT_SENSITIVE_KEYS`, `DEFAULT_REDACTION_REPLACEMENT`) in `agentbenchkit.reporting` (`#9`).
- Synthetic travel-booking policy JSONL fixtures (`defective_run.jsonl`, `corrected_run.jsonl`), offline standalone quickstart (`examples/travel_booking_policy/README.md`), and integration tests (`#10`).
- Deterministic output assertion matchers (`exact_match`, `contains_text`, `matches_regex`, `json_matches`, `OutputEvaluator`) in `agentbenchkit.evaluators` (`#20`).
- Tool-call, trajectory policy, and budget assertions (`tool_called`, `tool_order`, `forbid_tools`, `require_state_before_tool`, `max_tool_calls`, `max_latency_ms`, `max_total_tokens`) in `agentbenchkit.evaluators.tools` and `agentbenchkit.evaluators.policies` (`#21`).
- Generic JSONL and OpenTelemetry-shaped trace importer (`load_trace_jsonl`, `load_trace_records`, `event_from_mapping`, `TraceImportError`) in `agentbenchkit.adapters` (`#22`).
- Sequential offline evaluation runner (`EvalRunner`, `AgentAdapter`, `CallableAgentAdapter`, `EvaluatorFn`) with cross-platform thread-based timeouts and structured error capture in `agentbenchkit.runners` (`#23`).
- Canonical JSON and PR-friendly Markdown report formatters (`format_report_json`, `format_report_markdown`) with fail-closed secret redaction enabled by default in `agentbenchkit.reporting.formatters` (`#24`).
- Baseline vs candidate report regression comparator (`compare_reports`, `ReportDiff`, `format_diff_markdown`) in `agentbenchkit.reporting.compare` (`#25`).
- Offline latency, token accounting, and cost estimation metrics (`summarize_latency`, `summarize_tokens`, `estimate_cost`, `LatencySummary`, `TokenSummary`, `ModelPricing`, `CostEstimate`) in `agentbenchkit.reporting.metrics` (`#26`).
- JUnit XML report formatter (`format_report_junit_xml`) and GitHub Actions step summary helper (`write_github_step_summary`) with default secret redaction and illegal XML 1.0 character stripping in `agentbenchkit.reporting.junit` (`#27`).
- Standard-library JSON evaluation suite config loader and schema validator (`load_suite_json`, `parse_suite_mapping`, `SuiteConfig`, `AssertionSpec`, `SuiteConfigError`, `SUPPORTED_ASSERTION_TYPES`) in `agentbenchkit.config` (`#28`).
- Content-addressed, JSON-only offline evaluation cache (`CACHE_SCHEMA_VERSION`, `JsonEvalCache`, `build_cache_key`) with atomic writes, optional TTL expiration, and default secret redaction in `agentbenchkit.cache` (`#29`).
- Configurable retry and exponential backoff policies (`RetryPolicy`, `compute_backoff_delay`, `RETRYABLE_DEFAULT_STATUSES`, `should_retry_status`) in `agentbenchkit.runners.retry` (with `RetryPolicy` and `compute_backoff_delay` re-exported from `agentbenchkit.runners`) and `EvalRunner.run_task_with_attempts` (`#30`).
- Bounded concurrent task execution via `EvalRunner.run_suite(..., max_workers=...)` preserving input task order (`#31`).
- Public API re-exports across top-level `agentbenchkit`, `agentbenchkit.evaluators`, and `agentbenchkit.reporting` with parity unit tests (`#32`).
- Offline CLI subcommands (`validate`, `run`, `compare`) with CI-friendly exit codes (`0`/`1`/`2`) in `agentbenchkit.cli`, plus canonical report JSON loader (`load_report_json`, `report_from_dict`) in `agentbenchkit.reporting.io` (`#34`).

### Changed

- Updated `README.md`, `CHANGELOG.md`, `docs/architecture.md`, and `docs/roadmap.md` to reflect repository state on `main` (`#33`).

### Fixed

- Closed container mutability holes, required explicit `created_at` on `EvalReport`, and avoided unsafe floating-point equality checks in core evaluation contracts (`#8`).

### Security

- Closed inline header, JSON, quoted key/value, and ReDoS issues in the recursive secret redaction engine (`#9`).

### CI

- Committed `uv.lock` and hardened CI workflow installs with `uv sync --frozen`, `UV_PYTHON_DOWNLOADS=never`, and `--only-binary :all: --no-deps` wheel smoke testing (`#12`).
