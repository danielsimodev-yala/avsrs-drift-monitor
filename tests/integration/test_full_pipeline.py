"""Integration test: full simulate → persist → detect → alert pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest

from avsrs_drift_monitor.alerts.model import Alert, AlertLevel
from avsrs_drift_monitor.alerts.sinks import CallbackSink
from avsrs_drift_monitor.detectors.ewma import EWMADetector
from avsrs_drift_monitor.detectors.zscore import RollingZScoreDetector
from avsrs_drift_monitor.historian.sqlite_reader import SqliteHistorian
from avsrs_drift_monitor.simulator.telemetry import (
    DriftConfig,
    DriftType,
    TelemetrySimulator,
    write_simulation_to_sqlite,
)


@pytest.fixture(scope="module")
def biased_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("db")
    cfg = DriftConfig(
        drift_type=DriftType.BIAS,
        magnitude=6.0,
        onset_fraction=0.5,
        sensor_id="imu_0",
        channel="accel_x",
    )
    sim = TelemetrySimulator(duration_s=60.0, drift_config=cfg, seed=99)
    records = sim.generate()
    return write_simulation_to_sqlite(records, tmp / "biased.sqlite")


def test_pipeline_produces_critical_alert(biased_db: Path) -> None:
    """End-to-end: large bias drift must trigger at least one CRITICAL alert."""
    collected: list[Alert] = []
    sink = CallbackSink(collected.append, min_level=AlertLevel.OK)

    with SqliteHistorian(biased_db) as historian:
        records = historian.query(
            "imu_0", "accel_x",
            start=historian.get_latest("imu_0", "accel_x").timestamp.__class__.min,  # type: ignore[union-attr]
            end=historian.get_latest("imu_0", "accel_x").timestamp.__class__.max,    # type: ignore[union-attr]
        )

    # Fallback: get all records via full-range workaround
    from datetime import datetime, timezone

    with SqliteHistorian(biased_db) as historian:
        records = historian.query(
            "imu_0", "accel_x",
            start=datetime(2000, 1, 1, tzinfo=timezone.utc),
            end=datetime(2100, 1, 1, tzinfo=timezone.utc),
        )

    assert len(records) > 0

    ewma = EWMADetector(alpha=0.1, threshold_sigma=3.0, warmup_samples=30)
    zscore = RollingZScoreDetector(window_size=60, warn_threshold=2.5, critical_threshold=3.5)

    for rec in records:
        for det, name in [(ewma, "ewma"), (zscore, "zscore")]:
            result = det.update(rec.timestamp, rec.sensor_id, rec.channel, rec.value)
            if result.severity.value > 0:
                alert = Alert.from_detection(result, detector=name)
                sink.emit(alert)

    criticals = [a for a in collected if a.level >= AlertLevel.CRITICAL]
    assert len(criticals) > 0, (
        "Expected at least one CRITICAL alert from 6σ bias drift injection. "
        f"Got {len(collected)} total alerts, 0 CRITICAL."
    )


def test_pipeline_no_drift_no_critical(tmp_path: Path) -> None:
    """No drift → no CRITICAL alerts."""
    cfg = DriftConfig(drift_type=DriftType.NONE)
    sim = TelemetrySimulator(duration_s=30.0, drift_config=cfg, seed=7)
    db = write_simulation_to_sqlite(sim.generate(), tmp_path / "nodrift.sqlite")

    collected: list[Alert] = []
    sink = CallbackSink(collected.append, min_level=AlertLevel.OK)

    from datetime import datetime, timezone

    with SqliteHistorian(db) as historian:
        records = historian.query(
            "imu_0", "accel_x",
            start=datetime(2000, 1, 1, tzinfo=timezone.utc),
            end=datetime(2100, 1, 1, tzinfo=timezone.utc),
        )

    ewma = EWMADetector(alpha=0.1, threshold_sigma=3.0, warmup_samples=30)
    zscore = RollingZScoreDetector(window_size=60, warn_threshold=2.5, critical_threshold=3.5)

    for rec in records:
        for det, name in [(ewma, "ewma"), (zscore, "zscore")]:
            result = det.update(rec.timestamp, rec.sensor_id, rec.channel, rec.value)
            if result.severity.value > 0:
                alert = Alert.from_detection(result, detector=name)
                sink.emit(alert)

    criticals = [a for a in collected if a.level >= AlertLevel.CRITICAL]
    assert len(criticals) == 0, f"No drift injected but got {len(criticals)} CRITICAL alerts"
