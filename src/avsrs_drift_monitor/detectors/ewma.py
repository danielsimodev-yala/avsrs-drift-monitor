"""EWMA (Exponentially Weighted Moving Average) drift detector.

Tracks the EWMA of incoming samples and raises an alert when the deviation
from the long-run mean exceeds *threshold* standard deviations.

Reference: Roberts, S. W. (1959). Control Chart Tests Based on Geometric Moving Averages.
"""

from __future__ import annotations

import math
from datetime import datetime

from avsrs_drift_monitor.detectors.base import DetectionResult, DetectorBase, Severity


class EWMADetector(DetectorBase):
    """Single-channel EWMA-based drift detector.

    Parameters
    ----------
    alpha:
        Smoothing factor in (0, 1). Lower values give more smoothing.
    threshold_sigma:
        Alert threshold in units of estimated standard deviation.
    warmup_samples:
        Number of samples before alerting is enabled (accumulates baseline stats).
    """

    def __init__(
        self,
        alpha: float = 0.1,
        threshold_sigma: float = 3.0,
        warmup_samples: int = 30,
    ) -> None:
        if not 0 < alpha < 1:
            raise ValueError(f"alpha must be in (0, 1), got {alpha}")
        if threshold_sigma <= 0:
            raise ValueError(f"threshold_sigma must be > 0, got {threshold_sigma}")
        if warmup_samples < 2:
            raise ValueError(f"warmup_samples must be >= 2, got {warmup_samples}")

        self.alpha = alpha
        self.threshold_sigma = threshold_sigma
        self.warmup_samples = warmup_samples
        self.reset()

    # ------------------------------------------------------------------
    # DetectorBase
    # ------------------------------------------------------------------

    def reset(self) -> None:
        self._ewma: float | None = None
        self._ewma_var: float | None = None   # variance of the EWMA estimator
        self._n = 0
        self._sum = 0.0
        self._sum_sq = 0.0

    def update(
        self,
        timestamp: datetime,
        sensor_id: str,
        channel: str,
        value: float,
    ) -> DetectionResult:
        self._n += 1
        self._sum += value
        self._sum_sq += value * value

        if self._ewma is None:
            self._ewma = value
            self._ewma_var = 0.0
        else:
            self._ewma = self.alpha * value + (1 - self.alpha) * self._ewma

        # Welford online variance for baseline std estimation
        baseline_mean = self._sum / self._n
        if self._n > 1:
            baseline_var = (self._sum_sq - self._n * baseline_mean**2) / (self._n - 1)
            baseline_std = math.sqrt(max(baseline_var, 1e-12))
        else:
            baseline_std = 1e-6

        deviation = abs(self._ewma - baseline_mean)
        threshold = self.threshold_sigma * baseline_std

        if self._n < self.warmup_samples:
            sev = Severity.OK
            msg = f"warming up ({self._n}/{self.warmup_samples})"
        elif deviation >= threshold:
            sigma_count = deviation / baseline_std
            if sigma_count >= self.threshold_sigma * 1.5:
                sev = Severity.CRITICAL
            elif sigma_count >= self.threshold_sigma:
                sev = Severity.WARNING
            else:
                sev = Severity.INFO
            msg = (
                f"EWMA deviation {deviation:.4f} exceeds {self.threshold_sigma}σ threshold "
                f"(baseline_std={baseline_std:.4f}, ewma={self._ewma:.4f})"
            )
        else:
            sev = Severity.OK
            msg = f"OK (ewma={self._ewma:.4f}, deviation={deviation:.4f})"

        return DetectionResult(
            timestamp=timestamp,
            sensor_id=sensor_id,
            channel=channel,
            severity=sev,
            statistic=deviation / baseline_std if baseline_std else 0.0,
            threshold=self.threshold_sigma,
            message=msg,
        )
