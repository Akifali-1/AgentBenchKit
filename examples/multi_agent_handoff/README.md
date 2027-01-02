# Multi-Agent Handoff Evaluation Example (Offline)

This worked example evaluates a three-agent refund workflow (`triage-agent` -> `specialist-agent` -> `verifier-agent` -> `specialist-agent`) using deterministic AgentBenchKit assertions with zero network access and zero API keys.

## Files

- [`suite.json`](suite.json) — AgentBenchKit suite config (`schema_version: "1.0"`) enforcing handoff tool ordering, verifier invocation, structured `issue_refund` arguments, `verification_state` preconditions, forbidden tools, and a tool-call budget.
- [`tests/fixtures/multi_agent_handoff/valid_handoff.jsonl`](../../tests/fixtures/multi_agent_handoff/valid_handoff.jsonl) — compliant trace that passes all assertions.
- [`tests/fixtures/multi_agent_handoff/defective_handoff.jsonl`](../../tests/fixtures/multi_agent_handoff/defective_handoff.jsonl) — defective trace that skips `verifier-agent` and calls `issue_refund` while `verification_state` is `"pending"`.

## Run with the CLI

From the repository root:

```bash
# 1. Validate the suite and both synthetic traces (exit 0)
agentbenchkit validate examples/multi_agent_handoff/suite.json
agentbenchkit validate tests/fixtures/multi_agent_handoff/valid_handoff.jsonl
agentbenchkit validate tests/fixtures/multi_agent_handoff/defective_handoff.jsonl

# 2. Evaluate the compliant handoff (exit 0)
agentbenchkit run tests/fixtures/multi_agent_handoff/valid_handoff.jsonl \
  --suite examples/multi_agent_handoff/suite.json \
  --format json \
  --output baseline.json

# 3. Evaluate the defective handoff (exit 1)
agentbenchkit run tests/fixtures/multi_agent_handoff/defective_handoff.jsonl \
  --suite examples/multi_agent_handoff/suite.json \
  --format json \
  --output candidate.json

# 4. Compare reports to flag the regression (exit 1)
agentbenchkit compare baseline.json candidate.json --format markdown
```

## Assertions Checked

| Assertion | Type | What it catches |
| --- | --- | --- |
| `handoff_tool_sequence` | `tool_order` | Missing or out-of-order steps across triage, lookup, policy check, verification, and refund execution. |
| `verifier_called_once` | `tool_called` | Skipped or duplicated `verify_refund_approval` call. |
| `issue_refund_expected_args` | `tool_called` | Missing or mismatched `order_id`, `amount_usd`, or `currency` arguments on `issue_refund`. |
| `verification_required_before_refund` | `require_state_before_tool` | Refund issued while `verification_state` is `"pending"`, `"denied"`, or missing. |
| `no_bypass_tools` | `forbid_tools` | Disallowed override tools (`bypass_verification`, `delete_account`). |
| `tool_call_budget` | `max_tool_calls` | Runaway tool-call loops exceeding 6 calls. |

## Verification with `pytest`

```bash
pytest -m integration tests/integration/test_multi_agent_fixtures.py
```

See [tests/fixtures/multi_agent_handoff/README.md](../../tests/fixtures/multi_agent_handoff/README.md) for the event schema and run comparison, and [docs/ci-integration.md](../../docs/ci-integration.md) for GitHub Actions usage.
