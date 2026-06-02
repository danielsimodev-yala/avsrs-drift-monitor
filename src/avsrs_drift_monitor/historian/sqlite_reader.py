"""Read-only SQLite historian implementation.

Schema (auto-created on first open for simulator output):
    CREATE TABLE telemetry (
        id          INTEGER PRIMARY KEY,
        timestamp   TEXT NOT NULL,          -- ISO-8601 UTC
        sensor_id   TEXT NOT NULL,
        channel     TEXT NOT NULL,
        value       REAL NOT NULL,
        unit        TEXT DEFAULT '',
        quality     REAL DEFAULT 1.0
    );
    CREATE INDEX idx_ts   ON telemetry(sensor_id, channel, timestamp);

SAFETY: Only SELECT statements are issued. No DML or DDL is executed by this class.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from avsrs_drift_monitor.historian.base import HistorianBase, TelemetryRecord

_ISO_FMT = "%Y-%m-%dT%H:%M:%S.%f"


def _parse_ts(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.strptime(raw, _ISO_FMT).replace(tzinfo=timezone.utc)


class SqliteHistorian(HistorianBase):
    """Read-only historian backed by a SQLite database file."""

    def __init__(self, db_path: str | Path) -> None:
        path = Path(db_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Historian database not found: {path}")
        # uri=True + mode=ro enforces read-only at the OS level
        uri = f"file:{path}?mode=ro"
        self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

    # ------------------------------------------------------------------
    # HistorianBase implementation
    # ------------------------------------------------------------------

    def query(
        self,
        sensor_id: str,
        channel: str,
        start: datetime,
        end: datetime,
    ) -> list[TelemetryRecord]:
        sql = """
            SELECT timestamp, sensor_id, channel, value, unit, quality
            FROM telemetry
            WHERE sensor_id = ?
              AND channel   = ?
              AND timestamp >= ?
              AND timestamp <  ?
            ORDER BY timestamp ASC
        """
        rows = self._conn.execute(
            sql,
            (sensor_id, channel, start.isoformat(), end.isoformat()),
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_latest(self, sensor_id: str, channel: str) -> TelemetryRecord | None:
        sql = """
            SELECT timestamp, sensor_id, channel, value, unit, quality
            FROM telemetry
            WHERE sensor_id = ? AND channel = ?
            ORDER BY timestamp DESC
            LIMIT 1
        """
        row = self._conn.execute(sql, (sensor_id, channel)).fetchone()
        return self._row_to_record(row) if row else None

    def list_sensors(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT sensor_id FROM telemetry ORDER BY sensor_id"
        ).fetchall()
        return [r[0] for r in rows]

    def list_channels(self, sensor_id: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT channel FROM telemetry WHERE sensor_id = ? ORDER BY channel",
            (sensor_id,),
        ).fetchall()
        return [r[0] for r in rows]

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TelemetryRecord:
        return TelemetryRecord(
            timestamp=_parse_ts(row["timestamp"]),
            sensor_id=row["sensor_id"],
            channel=row["channel"],
            value=float(row["value"]),
            unit=row["unit"] or "",
            quality=float(row["quality"]),
        )

    def __enter__(self) -> "SqliteHistorian":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
