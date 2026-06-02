"""Synthetic telemetry generator with injectable drift profiles.

Generates plausible AV sensor streams (IMU, GPS, LiDAR, Camera exposure) and can
inject configurable drift at a specified onset time for validation / testing.
"""

from __future__ import annotations

import random
import sqlite3
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

import numpy as np

from avsrs_drift_monitor.historian.base import TelemetryRecord

# ---------------------------------------------------------------------------
# Drift taxonomy
# ---------------------------------------------------------------------------


class DriftType(StrEnum):
    NONE = "none"
    BIAS = "bias"          # constant additive offset
    SCALE = "scale"        # multiplicative gain error
    NOISE = "noise"        # variance explosion
    RAMP = "ramp"          # linearly growing bias
    SUDDEN = "sudden"      # step change (sensor fault)


@dataclass
class DriftConfig:
    """Parameters controlling injected drift."""

    drift_type: DriftType = DriftType.NONE
    magnitude: float = 0.0          # bias/scale factor / noise multiplier
    onset_fraction: float = 0.5     # fraction of total duration at which drift begins
    sensor_id: str = "imu_0"
    channel: str = "accel_x"


# ---------------------------------------------------------------------------
# Sensor profiles
# ---------------------------------------------------------------------------

_SENSOR_PROFILES: dict[str, dict[str, tuple[float, float]]] = {
    # sensor_id -> {channel: (nominal_mean, nominal_std)}
    "imu_0": {
        "accel_x": (0.0, 0.05),
        "accel_y": (0.0, 0.05),
        "accel_z": (9.81, 0.05),
        "gyro_z": (0.0, 0.003),
    },
    "gps_0": {
        "lat_err_m": (0.0, 0.8),
        "lon_err_m": (0.0, 0.8),
        "hdop": (1.2, 0.15),
    },
    "lidar_0": {
        "range_bias_m": (0.0, 0.02),
        "return_intensity": (128.0, 12.0),
    },
    "camera_0": {
        "exposure_ms": (15.0, 1.5),
        "focus_score": (0.92, 0.04),
    },
}


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------


class TelemetrySimulator:
    """Generates time-series TelemetryRecord streams with optional drift injection."""

    def __init__(
        self,
        duration_s: float = 120.0,
        sample_rate_hz: float = 10.0,
        drift_config: DriftConfig | None = None,
        seed: int | None = 42,
    ) -> None:
        self.duration_s = duration_s
        self.sample_rate_hz = sample_rate_hz
        self.drift_config = drift_config or DriftConfig()
        self._rng = np.random.default_rng(seed)
        self._py_rng = random.Random(seed)

    def generate(self, start_time: datetime | None = None) -> list[TelemetryRecord]:
        """Return a flat list of all simulated records."""
        return list(self._iter_records(start_time))

    def _iter_records(self, start_time: datetime | None = None) -> Iterator[TelemetryRecord]:
        t0 = start_time or datetime.now(tz=UTC)
        dt = timedelta(seconds=1.0 / self.sample_rate_hz)
        n_samples = int(self.duration_s * self.sample_rate_hz)
        onset_idx = int(n_samples * self.drift_config.onset_fraction)

        for i in range(n_samples):
            ts = t0 + dt * i
            for sensor_id, channels in _SENSOR_PROFILES.items():
                for channel, (mean, std) in channels.items():
                    value = float(self._rng.normal(mean, std))
                    if i >= onset_idx:
                        value = self._apply_drift(
                            value, mean, std, i - onset_idx, sensor_id, channel
                        )
                    yield TelemetryRecord(
                        timestamp=ts,
                        sensor_id=sensor_id,
                        channel=channel,
                        value=value,
                        unit=_UNITS.get(channel, ""),
                        quality=1.0,
                    )

    def _apply_drift(
        self,
        value: float,
        mean: float,
        std: float,
        steps_since_onset: int,
        sensor_id: str,
        channel: str,
    ) -> float:
        cfg = self.drift_config
        if sensor_id != cfg.sensor_id or channel != cfg.channel:
            return value

        match cfg.drift_type:
            case DriftType.BIAS:
                return value + cfg.magnitude * std
            case DriftType.SCALE:
                return value * (1.0 + cfg.magnitude)
            case DriftType.NOISE:
                extra_noise = float(self._rng.normal(0, abs(cfg.magnitude) * std))
                return value + extra_noise
            case DriftType.RAMP:
                half = self.duration_s * self.sample_rate_hz * 0.5
                ramp = cfg.magnitude * std * steps_since_onset / half
                return value + ramp
            case DriftType.SUDDEN:
                return mean + cfg.magnitude * std
            case _:
                return value


_UNITS: dict[str, str] = {
    "accel_x": "m/s²",
    "accel_y": "m/s²",
    "accel_z": "m/s²",
    "gyro_z": "rad/s",
    "lat_err_m": "m",
    "lon_err_m": "m",
    "hdop": "",
    "range_bias_m": "m",
    "return_intensity": "",
    "exposure_ms": "ms",
    "focus_score": "",
}


# ---------------------------------------------------------------------------
# Persistence helper (used by CLI; simulator itself is read-only)
# ---------------------------------------------------------------------------


def write_simulation_to_sqlite(
    records: list[TelemetryRecord],
    db_path: str | Path | None = None,
) -> Path:
    """Persist *records* to a new SQLite file for subsequent read-only analysis.

    Returns the path to the created file. If *db_path* is None a temp file is used.
    This function is the ONLY place in the codebase that writes to a database and it
    is intentionally isolated here, away from HistorianBase and its subclasses.
    """
    if db_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        path = Path(tmp.name)
        tmp.close()
    else:
        path = Path(db_path)

    conn = sqlite3.connect(str(path))
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS telemetry (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT NOT NULL,
                sensor_id   TEXT NOT NULL,
                channel     TEXT NOT NULL,
                value       REAL NOT NULL,
                unit        TEXT DEFAULT '',
                quality     REAL DEFAULT 1.0
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ts ON telemetry(sensor_id, channel, timestamp)"
        )
        conn.executemany(
            "INSERT INTO telemetry (timestamp, sensor_id, channel, value, unit, quality) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (r.timestamp.isoformat(), r.sensor_id, r.channel, r.value, r.unit, r.quality)
                for r in records
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return path
