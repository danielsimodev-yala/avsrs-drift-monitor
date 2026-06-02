# AVSRS Drift Monitor

**Autonomous Vehicle Sensor Readiness System – Drift Monitor**

A safety-critical, **read-only** telemetry drift detection system for autonomous vehicle sensors.
The system monitors sensor health by detecting statistical drift in time-series telemetry data
using EWMA and rolling z-score algorithms, then raises advisory alerts.

> **Safety guarantee**: this software has **zero write access** to any historian, PLC, or
> control system. It is purely advisory — no actuation path exists.

---

## Quick Start

```bash
pip install -e ".[dev]"

# Simulate telemetry with injected drift and monitor for alerts
avsrs-drift-monitor simulate --duration 60 --drift-type bias --drift-magnitude 3.5

# Run against a recorded SQLite historian
avsrs-drift-monitor run --db path/to/telemetry.sqlite --sensor imu_accel_x

# Generate a drift report
avsrs-drift-monitor report --db path/to/telemetry.sqlite --output report.json
```

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

### Components

| Component | Purpose |
|-----------|---------|
| `historian` | Read-only interface to telemetry stores (SQLite, extensible) |
| `simulator` | Synthetic telemetry generator with injectable drift profiles |
| `detectors` | EWMA and rolling z-score statistical drift detectors |
| `alerts` | Advisory alert model and pluggable sinks (console, file, callback) |
| `cli` | `simulate`, `run`, `report` commands |

## Safety Model

See [SAFETY.md](SAFETY.md).

**Key properties:**
- **No write path**: `HistorianBase` exposes only `query()` and `get_latest()`. The guard
  test `tests/test_safety_guard.py` asserts no `write`, `insert`, `update`, `delete`,
  `execute`, or `commit` method exists anywhere in the `historian` or `cli` packages.
- **Advisory-only alerts**: Alerts carry no actuation command. The system raises `CRITICAL`
  when drift magnitude exceeds the configured threshold, but takes no autonomous action.
- **Fail-safe defaults**: Detectors default to raising alerts on insufficient data rather
  than silently passing.

## Security Model

See [SECURITY.md](SECURITY.md).

**Key properties:**
- No network listeners; the system is a pure consumer.
- SQLite paths are validated and sandboxed to the working directory.
- No `eval`, `exec`, or dynamic import in any code path.
- Dependencies pinned with lower bounds; supply-chain checked via Dependabot.

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Lint
ruff check .

# Type check
mypy src

# Test (≥85% coverage required)
pytest

# All-in-one
ruff check . && mypy src && pytest
```

## CI

GitHub Actions runs `ruff check`, `mypy --strict`, and `pytest --cov-fail-under=85` on every
push and pull request. See `.github/workflows/ci.yml`.

## License

MIT © Daniel Simonov
