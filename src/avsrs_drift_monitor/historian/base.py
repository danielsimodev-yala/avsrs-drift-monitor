"""Read-only base interface for telemetry historians.

SAFETY: No write, insert, update, delete, execute, or commit methods exist on this interface
or any of its implementations. The historian is a pure read path.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class TelemetryRecord:
    """Immutable snapshot of a single sensor measurement."""

    timestamp: datetime
    sensor_id: str
    channel: str
    value: float
    unit: str = ""
    quality: float = 1.0  # 0.0 = bad, 1.0 = good
    tags: dict[str, str] = field(default_factory=dict)


class HistorianBase(abc.ABC):
    """Abstract read-only historian interface.

    Concrete implementations MUST NOT expose any method that modifies the
    underlying data store. The CI safety-guard test enforces this constraint.
    """

    @abc.abstractmethod
    def query(
        self,
        sensor_id: str,
        channel: str,
        start: datetime,
        end: datetime,
    ) -> list[TelemetryRecord]:
        """Return records for *sensor_id/channel* in the half-open interval [start, end)."""

    @abc.abstractmethod
    def get_latest(self, sensor_id: str, channel: str) -> TelemetryRecord | None:
        """Return the most recent record for *sensor_id/channel*, or None if absent."""

    @abc.abstractmethod
    def list_sensors(self) -> list[str]:
        """Return all sensor IDs present in this historian."""

    @abc.abstractmethod
    def list_channels(self, sensor_id: str) -> list[str]:
        """Return all channels for *sensor_id*."""

    def close(self) -> None:  # noqa: B027 – intentional non-abstract default
        """Release any held resources. Subclasses may override."""
