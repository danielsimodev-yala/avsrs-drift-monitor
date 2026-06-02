"""Unit tests for telemetry simulator."""

from __future__ import annotations

from pathlib import Path

import pytest

from avsrs_drift_monitor.historian.base import TelemetryRecord
from avsrs_drift_monitor.historian.sqlite_reader import SqliteHistorian
from avsrs_drift_monitor.simulator.telemetry import (
    DriftConfig,
    DriftType,
    TelemetrySimulator,
    write_simulation_to_sqlite,
)


def test_simulate_returns_records() -> None:
    sim = TelemetrySimulator(duration_s=5.0, seed=0)
    records = sim.generate()
    assert len(records) > 0
    assert all(isinstance(r, TelemetryRecord) for r in records)


def test_simulate_deterministic() -> None:
    sim1 = TelemetrySimulator(duration_s=5.0, seed=7)
    sim2 = TelemetrySimulator(duration_s=5.0, seed=7)
    r1 = sim1.generate()
    r2 = sim2.generate()
    vals1 = [r.value for r in r1 if r.sensor_id == "imu_0" and r.channel == "accel_x"]
    vals2 = [r.value for r in r2 if r.sensor_id == "imu_0" and r.channel == "accel_x"]
    assert vals1 == vals2


def test_drift_bias_shifts_mean() -> None:
    cfg = DriftConfig(drift_type=DriftType.BIAS, magnitude=10.0, onset_fraction=0.5,
                      sensor_id="imu_0", channel="accel_x")
    sim = TelemetrySimulator(duration_s=20.0, drift_config=cfg, seed=1)
    records = [r for r in sim.generate() if r.sensor_id == "imu_0" and r.channel == "accel_x"]
    n = len(records)
    pre = [r.value for r in records[: n // 2]]
    post = [r.value for r in records[n // 2 :]]
    assert sum(post) / len(post) > sum(pre) / len(pre) + 0.1


def test_drift_sudden_creates_step() -> None:
    cfg = DriftConfig(drift_type=DriftType.SUDDEN, magnitude=20.0, onset_fraction=0.5,
                      sensor_id="imu_0", channel="accel_x")
    sim = TelemetrySimulator(duration_s=10.0, drift_config=cfg, seed=2)
    records = [r for r in sim.generate() if r.sensor_id == "imu_0" and r.channel == "accel_x"]
    n = len(records)
    pre_mean = sum(r.value for r in records[: n // 2]) / (n // 2)
    post_mean = sum(r.value for r in records[n // 2 :]) / (n - n // 2)
    assert abs(post_mean - pre_mean) > 0.5


@pytest.mark.parametrize("drift_type", list(DriftType))
def test_all_drift_types_produce_records(drift_type: DriftType) -> None:
    cfg = DriftConfig(drift_type=drift_type, magnitude=3.0)
    sim = TelemetrySimulator(duration_s=5.0, drift_config=cfg, seed=0)
    records = sim.generate()
    assert len(records) > 0


def test_write_simulation_to_sqlite_round_trip(tmp_path: Path) -> None:
    sim = TelemetrySimulator(duration_s=5.0, seed=42)
    records = sim.generate()
    db_path = write_simulation_to_sqlite(records, tmp_path / "sim.sqlite")
    assert db_path.exists()

    with SqliteHistorian(db_path) as h:
        sensors = h.list_sensors()
    assert "imu_0" in sensors


def test_write_simulation_temp_file() -> None:
    sim = TelemetrySimulator(duration_s=3.0, seed=0)
    records = sim.generate()
    db_path = write_simulation_to_sqlite(records)
    try:
        assert db_path.exists()
        with SqliteHistorian(db_path) as h:
            assert len(h.list_sensors()) > 0
    finally:
        db_path.unlink(missing_ok=True)
