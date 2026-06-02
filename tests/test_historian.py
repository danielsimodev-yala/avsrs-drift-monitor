"""Unit tests for historian module."""

from __future__ import annotations

import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from avsrs_drift_monitor.historian.base import TelemetryRecord
from avsrs_drift_monitor.historian.sqlite_reader import SqliteHistorian


@pytest.fixture()
def sample_db(tmp_path: Path) -> Path:
    db = tmp_path / "test.sqlite"
    conn = sqlite3.connect(str(db))
    conn.execute("""
        CREATE TABLE telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            sensor_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT DEFAULT '',
            quality REAL DEFAULT 1.0
        )
    """)
    conn.execute("CREATE INDEX idx_ts ON telemetry(sensor_id, channel, timestamp)")
    rows = [
        ("2024-01-01T00:00:00.000000", "imu_0", "accel_x", 0.01, "m/s²", 1.0),
        ("2024-01-01T00:00:01.000000", "imu_0", "accel_x", 0.02, "m/s²", 1.0),
        ("2024-01-01T00:00:02.000000", "imu_0", "accel_x", -0.01, "m/s²", 1.0),
        ("2024-01-01T00:00:01.000000", "gps_0", "hdop", 1.1, "", 1.0),
    ]
    conn.executemany(
        "INSERT INTO telemetry (timestamp, sensor_id, channel, value, unit, quality) VALUES (?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()
    return db


def test_list_sensors(sample_db: Path) -> None:
    with SqliteHistorian(sample_db) as h:
        sensors = h.list_sensors()
    assert "imu_0" in sensors
    assert "gps_0" in sensors


def test_list_channels(sample_db: Path) -> None:
    with SqliteHistorian(sample_db) as h:
        channels = h.list_channels("imu_0")
    assert "accel_x" in channels


def test_query_range(sample_db: Path) -> None:
    start = datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    end = datetime(2024, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
    with SqliteHistorian(sample_db) as h:
        records = h.query("imu_0", "accel_x", start, end)
    assert len(records) == 2
    assert all(isinstance(r, TelemetryRecord) for r in records)
    assert all(r.sensor_id == "imu_0" for r in records)


def test_get_latest(sample_db: Path) -> None:
    with SqliteHistorian(sample_db) as h:
        rec = h.get_latest("imu_0", "accel_x")
    assert rec is not None
    assert rec.channel == "accel_x"
    assert rec.timestamp == datetime(2024, 1, 1, 0, 0, 2, tzinfo=timezone.utc)


def test_get_latest_missing(sample_db: Path) -> None:
    with SqliteHistorian(sample_db) as h:
        rec = h.get_latest("nonexistent", "channel")
    assert rec is None


def test_query_empty_range(sample_db: Path) -> None:
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = datetime(2025, 1, 2, tzinfo=timezone.utc)
    with SqliteHistorian(sample_db) as h:
        records = h.query("imu_0", "accel_x", start, end)
    assert records == []


def test_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        SqliteHistorian("/nonexistent/path/db.sqlite")


def test_context_manager(sample_db: Path) -> None:
    h = SqliteHistorian(sample_db)
    with h:
        sensors = h.list_sensors()
    assert len(sensors) > 0


def test_telemetry_record_immutable() -> None:
    rec = TelemetryRecord(
        timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
        sensor_id="s",
        channel="c",
        value=1.0,
    )
    with pytest.raises((AttributeError, TypeError)):
        rec.value = 2.0  # type: ignore[misc]
