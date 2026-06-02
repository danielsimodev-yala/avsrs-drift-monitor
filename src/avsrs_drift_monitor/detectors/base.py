"""Shared types for drift detectors."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum


class Severity(IntEnum):
    OK = 0
    INFO = 1
    WARNING = 2
    CRITICAL = 3


@dataclass(frozen=True)
class DetectionResult:
    timestamp: datetime
    sensor_id: str
    channel: str
    severity: Severity
    statistic: float        # the computed test statistic (z-score, EWMA deviation, …)
    threshold: float        # the threshold that was compared against
    message: str


class DetectorBase(abc.ABC):
    """Abstract base for streaming drift detectors."""

    @abc.abstractmethod
    def update(
        self,
        timestamp: datetime,
        sensor_id: str,
        channel: str,
        value: float,
    ) -> DetectionResult:
        """Ingest one sample and return a DetectionResult."""

    @abc.abstractmethod
    def reset(self) -> None:
        """Reset internal state."""
