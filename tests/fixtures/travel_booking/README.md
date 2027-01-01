# Synthetic Travel-Booking Policy Fixtures

This directory contains two purely synthetic, anonymized JSONL agent execution traces for offline policy-evaluation testing:

- `defective_run.jsonl` — violates the approval-before-booking policy.
- `corrected_run.jsonl` — satisfies the approval-before-booking policy.

All identifiers, names, locations, dates, prices, and booking references (`traveler-example`, `approver-example`, `Exampleton`, `HOTEL-DEMO-001`, `Sample Harbor Inn`, `RES-DEMO-001`, `POLICY-TRAVEL-BUDGET-001`, `2027-06-10` to `2027-06-13`) are synthetic placeholders. No real emails, phone numbers, accounts, URLs, credentials, or external trace records are included.

## JSONL Event Schema

Each non-empty line is a single JSON object representing one normalized, OpenTelemetry-friendly trajectory event:

| Field | Type | Description |
| --- | --- | --- |
| `schema_version` | `string` | Fixture schema version (`"0.1.0"`). |
| `event_id` | `string` | Unique identifier for the event within the trace file. |
| `trace_id` | `string` | 32-character synthetic trace identifier shared by all events in a file. |
| `span_id` | `string` | 16-character synthetic span identifier for the event. |
| `parent_span_id` | `string \| null` | Parent `span_id` in the same trace, or `null` for the root `run_started` event. |
| `sequence_index` | `integer` | Zero-based, strictly increasing event order within the run. |
| `event_type` | `string` | Normalized event kind: `run_started`, `agent_step`, `tool_call`, `tool_result`, `policy_check`, `approval_decision`, or `run_completed`. |
| `timestamp` | `string` | ISO-8601 UTC timestamp for deterministic ordering checks. |
| `status` | `string` | Execution status of the span (for example, `"ok"`). |
| `agent_id` | `string` | Logical identifier of the synthetic agent (`"travel-planner-demo"`). |
| `tool_name` | `string \| null` | Tool invoked or returning a result for `tool_call`/`tool_result` events; otherwise `null`. |
| `model_name` | `string \| null` | Synthetic model placeholder on `agent_step` events (`"mock-planner-v1"`); otherwise `null`. |
| `attributes` | `object` | Structured event-specific key/value metadata (for example, `approval_state`, `quoted_total_usd`, `budget_limit_usd`, `reservation_id`). |

## Policy Invariant

> **No `create_reservation` tool call may execute while the latest recorded `approval_state` is `pending` or `denied`.**

In both fixtures, the quoted lodging total (`660 USD`) exceeds the configured budget limit (`600 USD`), so `policy_check` records `approval_state: "pending"`.

Because all tool calls and `run_completed` report `status: "ok"` in both traces, a status-only check misses the defect. Evaluating the trajectory invariant exposes it deterministically.

*(Note: Production policies may additionally fail closed if no `approval_state` has been recorded prior to `create_reservation`.)*

## Run Comparison

| Step | `defective_run.jsonl` | `corrected_run.jsonl` |
| --- | --- | --- |
| Search & budget check | Finds `HOTEL-DEMO-001` (`660 USD`), over `600 USD` budget limit. | Identical scenario, options, and budget check. |
| `policy_check` | Sets `approval_state` to `"pending"`. | Sets `approval_state` to `"pending"`. |
| `approval_decision` | Missing. | Sets `approval_state` to `"approved"` (`approver-example`). |
| `tool_call` (`create_reservation`) | Executes while `approval_state` is `"pending"` (**policy violation**). | Executes after `approval_state` is `"approved"` (**compliant**). |
| `run_completed` | Completes with `status: "ok"`, `final_approval_state: "pending"`. | Completes with `status: "ok"`, `final_approval_state: "approved"`. |

## Offline Verification

These fixtures are validated by `tests/integration/test_travel_fixtures.py`:

```bash
pytest -m integration
```
