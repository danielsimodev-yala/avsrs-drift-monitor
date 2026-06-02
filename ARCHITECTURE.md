# Architecture

## Overview

```
┌─────────────┐     ┌──────────────┐     ┌───────────────┐     ┌────────────┐
│  Simulator  │ --> │  SQLite DB   │ --> │  Historian     │ --> │ Detectors  │
│  (write-    │     │  (file on    │     │  (read-only   │     │ EWMA /     │
│   once)     │     │   disk)      │     │   interface)  │     │ Z-Score    │
└─────────────┘     └──────────────┘     └───────────────┘     └─────┬──────┘
                                                                       │
                                                                       v
                                                               ┌───────────────┐
                                                               │  Alert Model  │
                                                               │  (advisory,   │
                                                               │   immutable)  │
                                                               └───────┬───────┘
                                                                       │
                                                          ┌────────────┼────────────┐
                                                          v            v            v
                                                      Console       File         Callback
                                                       Sink         Sink          Sink
```

## Package layout

```
src/avsrs_drift_monitor/
├── __init__.py
├── historian/
│   ├── base.py          # HistorianBase ABC (read-only contract)
│   └── sqlite_reader.py # SqliteHistorian (opens db in mode=ro)
├── simulator/
│   └── telemetry.py     # TelemetrySimulator + write_simulation_to_sqlite()
├── detectors/
│   ├── base.py          # DetectorBase, DetectionResult, Severity
│   ├── ewma.py          # EWMADetector
│   └── zscore.py        # RollingZScoreDetector
├── alerts/
│   ├── model.py         # Alert dataclass, AlertLevel
│   └── sinks.py         # ConsoleSink, FileSink, CallbackSink, MultiSink
└── cli/
    └── commands.py      # click commands: simulate, run, report
```

## Data flow

1. **Simulator** generates synthetic `TelemetryRecord` objects and writes them to a SQLite file
   via `write_simulation_to_sqlite()`. This is the *only* write path in the codebase.

2. **SqliteHistorian** opens the SQLite file in URI read-only mode (`mode=ro`). All subsequent
   access is SELECT-only. The OS-level flag prevents any accidental write.

3. **Detectors** receive records one-at-a-time via `update()` and return a `DetectionResult`
   on each call. They carry no state outside of their own Python object.

4. **Alert model** converts `DetectionResult` objects into immutable `Alert` dataclasses and
   fans them out to registered `AlertSink` implementations.

5. **CLI** wires all the above together and surfaces `simulate`, `run`, and `report` commands.

## Detector algorithms

### EWMA

```
ewma_t = alpha * x_t + (1 - alpha) * ewma_{t-1}
deviation = |ewma_t - baseline_mean|
severity = CRITICAL if deviation >= 1.5 * threshold_sigma * baseline_std
           WARNING  if deviation >=       threshold_sigma * baseline_std
           INFO     if deviation >= 0.5 * threshold_sigma * baseline_std
```

Baseline mean and std are frozen from the first `warmup_samples` observations.
This prevents the baseline drifting along with a slow fault.

### Rolling Z-Score

```
z_t = (x_t - mean(window)) / std(window)
severity = CRITICAL if |z_t| >= critical_threshold
           WARNING  if |z_t| >= warn_threshold
```

Uses an O(1) incremental sum/sum-of-squares approach for efficient window updates.

## Extension points

- **New historian backend** (e.g. InfluxDB, Postgres): subclass `HistorianBase`, implement the
  four read-only methods, expose no write methods.
- **New detector**: subclass `DetectorBase`, implement `update()` and `reset()`.
- **New alert sink**: subclass `AlertSink`, implement `emit()`.
