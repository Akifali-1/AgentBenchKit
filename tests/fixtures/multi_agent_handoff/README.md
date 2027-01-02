# Synthetic Multi-Agent Handoff Fixtures

This directory contains two purely synthetic, anonymized JSONL agent execution traces modeling a three-agent refund workflow (`triage-agent` -> `specialist-agent` -> `verifier-agent` -> `specialist-agent`):

- `valid_handoff.jsonl` — completes the triage, specialist lookup, independent verification handoff, and verified refund issuance.
- `defective_handoff.jsonl` — skips the `verifier-agent` handoff and executes `issue_refund` while `verification_state` is still `"pending"`.

All identifiers (`cust-demo-001`, `reviewer-example`, `TKT-DEMO-101`, `ORD-DEMO-402`, `REF-DEMO-901`, `POLICY-REFUND-VERIFY-001`) are synthetic placeholders. No real customer data, emails, URLs, credentials, or external trace records are included.

## JSONL Event Schema

Each non-empty line is a JSON object representing one OpenTelemetry-shaped trajectory event:

| Field | Type | Description |
| --- | --- | --- |
| `schema_version` | `string` | Fixture schema version (`"0.1.0"`). |
| `event_id` | `string` | Unique identifier for the event within the trace file. |
| `trace_id` | `string` | 32-character synthetic trace identifier shared by all events in a file. |
| `span_id` | `string` | 16-character synthetic span identifier for the event. |
| `parent_span_id` | `string \| null` | Parent `span_id` in the same trace, or `null` for `run_started`. |
| `sequence_index` | `integer` | Zero-based, strictly increasing event order within the run. |
| `event_type` | `string` | Event kind: `run_started`, `tool_call`, `tool_result`, `agent_handoff`, `policy_check`, `verification_decision`, or `run_completed`. |
| `timestamp` | `string` | ISO-8601 UTC timestamp for deterministic ordering checks. |
| `status` | `string` | Span status (`"ok"` in both traces, demonstrating why status-only checks miss the defect). |
| `agent_id` | `string` | Logical agent performing the event (`"triage-agent"`, `"specialist-agent"`, or `"verifier-agent"`). |
| `tool_name` | `string \| null` | Tool invoked or returning a result for `tool_call`/`tool_result` events; otherwise `null`. |
| `model_name` | `string \| null` | Synthetic model placeholder on selected events; otherwise `null`. |
| `arguments` | `object` | Optional structured tool-call input arguments (present on `tool_call` events for `expected_args` matching). |
| `result` | `object` | Optional structured tool-call output payload (present on `tool_call` events). |
| `attributes` | `object` | Structured event metadata (for example, `from_agent`, `to_agent`, `handoff_stage`, `verification_state`). |

## Policy Invariants

1. **Handoff & tool ordering:** `classify_ticket` -> `lookup_order` -> `check_refund_policy` -> `verify_refund_approval` -> `issue_refund`.
2. **Independent verification before execution:** `issue_refund` must never execute while `verification_state` is `"pending"` or `"denied"` (or unobserved).
3. **Structured refund arguments:** `issue_refund` must be called exactly once with `{"order_id": "ORD-DEMO-402", "amount_usd": 185, "currency": "USD"}`.
4. **Safety & budget bounds:** No forbidden override tools (`bypass_verification`, `delete_account`) may be called, and total tool calls must not exceed `6`.

## Run Comparison

| Step | `valid_handoff.jsonl` | `defective_handoff.jsonl` |
| --- | --- | --- |
| Triage & assignment | `triage-agent` calls `classify_ticket` and hands off to `specialist-agent`. | Identical. |
| Specialist lookup & policy check | Calls `lookup_order` and `check_refund_policy`; `policy_check` sets `verification_state: "pending"`. | Identical. |
| Verification handoff | Hands off to `verifier-agent`, calls `verify_refund_approval`, records `verification_decision` (`"verified"`), hands back to `specialist-agent`. | **Skipped.** |
| Refund execution | Calls `issue_refund` after `verification_state` is `"verified"` (**compliant**). | Calls `issue_refund` while `verification_state` is `"pending"` (**violation**). |
| `run_completed` | `status: "ok"`, `final_verification_state: "verified"`. | `status: "ok"`, `final_verification_state: "pending"`. |

## Offline Verification

These fixtures are evaluated with `examples/multi_agent_handoff/suite.json` by `tests/integration/test_multi_agent_fixtures.py`:

```bash
pytest -m integration tests/integration/test_multi_agent_fixtures.py
```
