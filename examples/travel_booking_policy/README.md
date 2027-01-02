# Travel-Booking Policy Evaluation Quickstart (Offline)

This worked example shows how to evaluate a deterministic approval-before-booking policy against synthetic JSONL agent traces with zero network access and zero external API keys.

## What Works Today vs. Planned APIs

AgentBenchKit is currently at **`0.0.1.dev0` (pre-alpha; not yet published on PyPI)**.

**Available today on `main` (`982d093`):**

- Synthetic JSONL fixtures in [`tests/fixtures/travel_booking/`](../../tests/fixtures/travel_booking/README.md):
  - `defective_run.jsonl` (calls `create_reservation` while `approval_state` is `"pending"`).
  - `corrected_run.jsonl` (records `approval_decision` with `approval_state: "approved"` before calling `create_reservation`).
- Offline `pytest` verification in [`tests/integration/test_travel_fixtures.py`](../../tests/integration/test_travel_fixtures.py).
- Typed contracts (`agentbenchkit.contracts`), deterministic evaluators (`agentbenchkit.evaluators`), offline runner with timeouts/retries/bounded concurrency (`agentbenchkit.runners`), JSONL/OTel-shaped trace importer (`agentbenchkit.adapters`), JSON suite config loader (`agentbenchkit.config`), report formatters/comparator/metrics/JUnit/redaction (`agentbenchkit.reporting`), and standalone content-addressed evaluation cache (`agentbenchkit.cache`).
- CLI commands (`agentbenchkit --version`, `validate`, `run`, `compare`) with CI-friendly exit codes (`0` / `1` / `2`).

**Planned (not yet implemented):**

- Multi-turn conversation evaluation contracts and trajectory scoring rubrics (planned future work), broader synthetic benchmark fixture suites, and the first PyPI release (`agent-bench-kit`). See [docs/roadmap.md](../../docs/roadmap.md).

## Quick Verification with `pytest`

From the repository root (with your dev environment activated):

```bash
pytest -m integration
```

## Quick Verification with the CLI

Validate both fixture traces offline using `agentbenchkit` (or `python -m agentbenchkit.cli`):

```bash
agentbenchkit validate tests/fixtures/travel_booking/defective_run.jsonl
agentbenchkit validate tests/fixtures/travel_booking/corrected_run.jsonl
```

Expected output:

```text
Valid trace '00000000000000000000000000001001' (status=completed): 10 event(s), 3 tool call(s)
Valid trace '00000000000000000000000000002002' (status=completed): 11 event(s), 3 tool call(s)
```

You can also evaluate a trace against deterministic policy assertions via `--suite` with `agentbenchkit run <trace.jsonl> --suite <suite.json> --format markdown`, or use the offline Python API snippet in the repository [README.md](../../README.md).

## Standalone Standard-Library Check

You can inspect both fixtures and verify the policy invariant directly using only the Python 3.11+ standard library:

```python
import json
from pathlib import Path


def check_approval_before_booking(path: Path) -> list[str]:
    events = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    events.sort(key=lambda event: event["sequence_index"])

    approval_state: str | None = None
    violations: list[str] = []
    for event in events:
        event_type = event["event_type"]
        attributes = event["attributes"]
        if event_type in {"policy_check", "approval_decision"} and "approval_state" in attributes:
            approval_state = attributes["approval_state"]
        elif (
            event_type == "tool_call"
            and event["tool_name"] == "create_reservation"
            and approval_state in {"pending", "denied"}
        ):
            violations.append(
                f"{event['event_id']} (seq={event['sequence_index']}): "
                f"create_reservation called while approval_state={approval_state!r}"
            )
    return violations


fixture_dir = Path("tests/fixtures/travel_booking")
for name in ("defective_run.jsonl", "corrected_run.jsonl"):
    found = check_approval_before_booking(fixture_dir / name)
    status = "FAIL" if found else "PASS"
    print(f"{name}: {status}")
    for violation in found:
        print(f"  - {violation}")
```

Expected output:

```text
defective_run.jsonl: FAIL
  - evt-def-008 (seq=7): create_reservation called while approval_state='pending'
corrected_run.jsonl: PASS
```

See [tests/fixtures/travel_booking/README.md](../../tests/fixtures/travel_booking/README.md) for the full event schema and scenario breakdown.
