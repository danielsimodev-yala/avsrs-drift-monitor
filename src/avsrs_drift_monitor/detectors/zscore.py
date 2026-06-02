"""Rolling z-score drift detector.

Computes z-score of each incoming sample relative to a fixed-size rolling window.
Raises CRITICAL when |z| >= critical_threshold, WARNING when |z| >= warn_threshold.
"""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime

from avsrs_drift_monitor.detectors.base import DetectionResult, DetectorBase, Severity


class RollingZScoreDetector(DetectorBase):
    """Rolling-window z-score detector.

    Parameters
    ----------
    window_size:
        Number of recent samples used to estimate mean and std.
    warn_threshold:
        |z| >= this value triggers WARNING.
    critical_threshold:
        |z| >= this value triggers CRITICAL.
    """

    def __init__(
        self,
        window_size: int = 60,
        warn_threshold: float = 2.5,
        critical_threshold: float = 3.5,
    ) -> None:
        if window_size < 3:
            raise ValueError(f"window_size must be >= 3, got {window_size}")
        if warn_threshold <= 0 or critical_threshold <= warn_threshold:
            raise ValueError(
                f"Thresholds must satisfy 0 < warn < critical, "
                f"got warn={warn_threshold}, critical={critical_threshold}"
            )
        self.window_size = window_size
        self.warn_threshold = warn_threshold
        self.critical_threshold = critical_threshold
        self.reset()

    # ------------------------------------------------------------------
    # DetectorBase
    # ------------------------------------------------------------------

    def reset(self) -> None:
        self._window: deque[float] = deque(maxlen=self.window_size)
        self._sum = 0.0
        self._sum_sq = 0.0

    def update(
        self,
        timestamp: datetime,
        sensor_id: str,
        channel: str,
        value: float,
    ) -> DetectionResult:
        # Evict oldest if window full
        if len(self._window) == self.window_size:
            old = self._window[0]
            self._sum -= old
            self._sum_sq -= old * old

        self._window.append(value)
        self._sum += value
        self._sum_sq += value * value
        n = len(self._window)

        if n < 3:
            return DetectionResult(
                timestamp=timestamp,
                sensor_id=sensor_id,
                channel=channel,
                severity=Severity.OK,
                statistic=0.0,
                threshold=self.warn_threshold,
                message=f"warming up ({n}/{self.window_size})",
            )

        mean = self._sum / n
        variance = (self._sum_sq / n) - mean**2
        std = math.sqrt(max(variance, 1e-12))
        z = (value - mean) / std
        abs_z = abs(z)

        if abs_z >= self.critical_threshold:
            sev = Severity.CRITICAL
        elif abs_z >= self.warn_threshold:
            sev = Severity.WARNING
        else:
            sev = Severity.OK

        msg = (
            f"z={z:.3f} (mean={mean:.4f}, std={std:.4f}, value={value:.4f})"
            if sev != Severity.OK
            else f"OK (z={z:.3f})"
        )

        return DetectionResult(
            timestamp=timestamp,
            sensor_id=sensor_id,
            channel=channel,
            severity=sev,
            statistic=abs_z,
            threshold=self.warn_threshold,
            message=msg,
        )
