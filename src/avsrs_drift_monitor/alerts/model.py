"""Advisory alert model.

Alerts are PURELY advisory — they carry no actuation command and have no path
to any control system or historian write interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum
from uuid import UUID, uuid4

from avsrs_drift_monitor.detectors.base import DetectionResult, Severity


class AlertLevel(IntEnum):
    OK = 0
    INFO = 1
    WARNING = 2
    CRITICAL = 3

    @classmethod
    def from_severity(cls, sev: Severity) -> "AlertLevel":
        return cls(int(sev))


@dataclass(frozen=True)
class Alert:
    """An immutable, advisory drift alert.

    Carries no control or actuation fields.
    """

    id: UUID
    raised_at: datetime
    sensor_id: str
    channel: str
    level: AlertLevel
    statistic: float
    threshold: float
    message: str
    detector: str = "unknown"
    tags: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_detection(cls, result: DetectionResult, detector: str = "unknown") -> "Alert":
        return cls(
            id=uuid4(),
            raised_at=result.timestamp,
            sensor_id=result.sensor_id,
            channel=result.channel,
            level=AlertLevel.from_severity(result.severity),
            statistic=result.statistic,
            threshold=result.threshold,
            message=result.message,
            detector=detector,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "id": str(self.id),
            "raised_at": self.raised_at.isoformat(),
            "sensor_id": self.sensor_id,
            "channel": self.channel,
            "level": self.level.name,
            "statistic": round(self.statistic, 6),
            "threshold": self.threshold,
            "message": self.message,
            "detector": self.detector,
            "tags": self.tags,
        }

    @property
    def is_actionable(self) -> bool:
        return self.level >= AlertLevel.WARNING
