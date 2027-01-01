## Linked Issue

Closes #

## Summary

<!-- Describe what changed and why. -->

## Root Cause (if bug fix)

<!-- Leave blank or write N/A for feature/docs PRs. -->

## Design Rationale & Scope

<!-- Explain key decisions, alternatives considered, and confirm unrelated files were not touched. -->

## Testing Performed

<!-- List exact commands run and actual results. Note any tests skipped or requiring live services. -->

```text
ruff check .
ruff format --check .
mypy src tests
pytest -m "not live" --cov=agentbenchkit --cov-report=term-missing
```

## Compatibility & Security Considerations

- [ ] No breaking public API changes (or documented below).
- [ ] No secrets, tokens, or sensitive traces committed.
- [ ] Tests run deterministically offline without live API keys.

## Known Limitations

<!-- Note anything deferred or out of scope. -->

## AI Assistance Disclosure

<!-- Note whether AI tools materially assisted with code, tests, or documentation. -->
