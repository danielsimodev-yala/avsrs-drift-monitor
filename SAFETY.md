# Safety Model

## Principle: Advisory-Only

AVSRS Drift Monitor is a **monitoring and alerting system only**. It has no actuation path.
Alerts are purely informational; no code in this repository sends commands to any vehicle
control system, PLC, actuator, or safety system.

## Read-Only Data Access

| Layer | Guarantee | Enforcement |
|-------|-----------|-------------|
| `HistorianBase` | No write methods in the abstract interface | API design |
| `SqliteHistorian` | Opens SQLite in URI `mode=ro` | OS-level flag; write calls raise `OperationalError` |
| Safety guard test | No `executemany/executescript/commit/rollback` calls in historian source; no DML in `execute()` literals | `tests/test_safety_guard.py` (AST + reflection) |
| CI | Safety guard test runs on every push and PR | `.github/workflows/ci.yml` |

## Fail-Safe Defaults

- **Insufficient data**: Detectors return `Severity.OK` during warmup rather than raising
  alerts, preventing false positives on system startup. Operators know to wait for the warmup
  window to elapse before trusting alarm silence.
- **Alert on error**: If a detector's state becomes inconsistent (assertion error), the
  exception propagates rather than silently swallowing the fault.
- **No implicit state mutation**: `TelemetryRecord` and `Alert` are immutable frozen dataclasses.
  Detector state is fully explicit and resettable via `reset()`.

## Scope Limitations

This software does **not**:
- Provide certified safety-function outputs (SIL/ASIL rating: none)
- Replace hardware safety monitors or watchdogs
- Make autonomous decisions
- Send network messages or control signals
- Persist alerts to any external system automatically

All alert routing is operator-configured and operator-managed.

## Threat Model for Safety

| Scenario | Mitigation |
|----------|-----------|
| Historian accidentally writes bad data | `mode=ro` + guard test + no write API |
| Detector raises false CRITICAL | Operator reviews context; alert is advisory only |
| Detector misses real drift | Use both EWMA and Z-score; tune thresholds; add more detectors |
| Simulator drift parameters produce no alerts | CLI warns; operator increases magnitude |
| Replay attack (stale telemetry) | Timestamps preserved; operator checks time range in report |
