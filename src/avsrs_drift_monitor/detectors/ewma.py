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
        self._n = 0
        # Warmup accumulators (frozen after warmup_samples)
        self._warmup_sum = 0.0
        self._warmup_sum_sq = 0.0
        # Frozen baseline (set once warmup completes)
        self._baseline_mean: float | None = None
        self._baseline_std: float | None = None

    def update(
        self,
        timestamp: datetime,
        sensor_id: str,
        channel: str,
        value: float,
    ) -> DetectionResult:
        self._n += 1

        # Phase 1 - warmup: accumulate statistics, do not alert
        if self._n <= self.warmup_samples:
            self._warmup_sum += value
            self._warmup_sum_sq += value * value
            self._ewma = value if self._ewma is None else (
                self.alpha * value + (1 - self.alpha) * self._ewma
            )
            if self._n == self.warmup_samples:
                # Freeze baseline from warmup window
                n = self.warmup_samples
                mean = self._warmup_sum / n
                var = max((self._warmup_sum_sq / n) - mean**2, 1e-12)
                self._baseline_mean = mean
                self._baseline_std = math.sqrt(var)
            return DetectionResult(
                timestamp=timestamp,
                sensor_id=sensor_id,
                channel=channel,
                severity=Severity.OK,
                statistic=0.0,
                threshold=self.threshold_sigma,
                message=f"warming up ({self._n}/{self.warmup_samples})",
            )

        # Phase 2 - active detection against frozen baseline
        assert self._baseline_mean is not None and self._baseline_std is not None
        assert self._ewma is not None
        self._ewma = self.alpha * value + (1 - self.alpha) * self._ewma

        deviation = abs(self._ewma - self._baseline_mean)
        sigma_count = deviation / self._baseline_std

        if sigma_count >= self.threshold_sigma * 1.5:
            sev = Severity.CRITICAL
        elif sigma_count >= self.threshold_sigma:
            sev = Severity.WARNING
        elif sigma_count >= self.threshold_sigma * 0.5:
            sev = Severity.INFO
        else:
            sev = Severity.OK

        if sev != Severity.OK:
            msg = (
                f"EWMA deviation {deviation:.4f} = {sigma_count:.2f}s "
                f"(baseline_std={self._baseline_std:.4f}, ewma={self._ewma:.4f})"
            )
        else:
            msg = f"OK (ewma={self._ewma:.4f}, deviation={deviation:.4f})"

        return DetectionResult(
            timestamp=timestamp,
            sensor_id=sensor_id,
            channel=channel,
            severity=sev,
            statistic=sigma_count,
            threshold=self.threshold_sigma,
            message=msg,
        )
