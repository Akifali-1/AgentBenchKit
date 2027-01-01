# Contributing to AgentBenchKit

Thank you for your interest in contributing to AgentBenchKit! This guide explains how to set up a development environment, run checks, and submit pull requests.

## Code of Conduct

All contributors are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to Contribute

- **Report bugs** using the bug report issue template with a minimal offline reproduction.
- **Propose enhancements** using the feature request issue template, describing the problem, expected behavior, and acceptance criteria.
- **Implement open issues** — check for existing pull requests and comment on the issue before starting work to avoid duplicate effort.
- **Improve documentation, fixtures, and tests**.

Look for `good first issue` and `help wanted` labels for well-scoped starting points.

## Development Setup

1. Fork `hmmmmubashir/AgentBenchKit` on GitHub and clone your fork:

   ```bash
   git clone https://github.com/<your-username>/AgentBenchKit.git
   cd AgentBenchKit
   git remote add upstream https://github.com/hmmmmubashir/AgentBenchKit.git
   ```

2. Create an isolated Python 3.11+ environment and install dev dependencies:

   ```bash
   uv venv
   uv pip install -e ".[dev]"
   ```

   *(If you do not use `uv`, `python -m venv .venv` followed by `pip install -e ".[dev]"` works identically.)*

3. Optionally enable pre-commit hooks:

   ```bash
   pre-commit install
   ```

## Branching & Commit Conventions

- Sync your fork with `upstream/main` before starting new work.
- Create a dedicated branch per issue:
  - `feat/<issue>-<short-description>`
  - `fix/<issue>-<short-description>`
  - `test/<issue>-<short-description>`
  - `refactor/<issue>-<short-description>`
  - `docs/<issue>-<short-description>`
- Follow [Conventional Commits](https://www.conventionalcommits.org/) where practical (e.g., `feat: add immutable task contract`, `fix: handle empty tool call arguments`).
- Keep pull requests focused on one coherent change. Do not bundle unrelated refactoring or formatting churn.

## Testing & Quality Requirements

Ordinary pull request checks must run **deterministically offline** with no live network calls or paid model API keys. Mark optional external tests with `@pytest.mark.live`.

Run before opening a PR:

```bash
ruff check .
ruff format --check .
mypy src tests
pytest -m "not live" --cov=agentbenchkit --cov-report=term-missing
```

If you change packaging metadata or build configuration, also run:

```bash
python -m build
twine check dist/*
```

## Design Principles

- **Standard-library-first:** Prefer Python stdlib modules in runtime code; justify any new runtime dependency clearly.
- **Typed and explicit:** Keep strict mypy passing across `src` and `tests` where applicable.
- **Fail closed on safety:** Never log secrets, execute untrusted contributor code in privileged workflows, or hide missing evidence behind silent defaults.
- **No fabricated claims:** Report exact commands run and real test results in your PR description.

## Pull Request Process

1. Fill out the PR template completely (linked issue, summary, rationale, testing performed, compatibility notes, and limitations).
2. Disclose significant AI assistance accurately in the PR description.
3. Wait for automated checks (CI, CodeQL/Dependency Review where applicable, and automated review feedback) and address blocking findings.
4. Maintainers review PRs for correctness, architecture, security, scope, and test quality.
5. Approved PRs are squash-merged to keep `main` history clean and readable.
