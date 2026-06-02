"""Unit tests for EWMA and rolling z-score detectors."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from avsrs_drift_monitor.detectors.base import Severity
from avsrs_drift_monitor.detectors.ewma import EWMADetector
from avsrs_drift_monitor.detectors.zscore import RollingZScoreDetector

_TS = datetime(2024, 1, 1, tzinfo=timezone.utc)
_SID = "imu_0"
_CH = "accel_x"


# ---------------------------------------------------------------------------
# EWMADetector
# ---------------------------------------------------------------------------


def test_ewma_warmup_ok() -> None:
    det = EWMADetector(warmup_samples=30)
    for i in range(25):
        result = det.update(_TS, _SID, _CH, float(i) * 0.001)
    assert result.severity == Severity.OK


def test_ewma_detects_bias() -> None:
    det = EWMADetector(alpha=0.2, threshold_sigma=3.0, warmup_samples=20)
    # warm up on zero-mean signal
    for _ in range(40):
        det.update(_TS, _SID, _CH, 0.0)
    # inject large bias
    result = None
    for _ in range(20):
        result = det.update(_TS, _SID, _CH, 100.0)
    assert result is not None
    assert result.severity >= Severity.WARNING


def test_ewma_critical_threshold() -> None:
    det = EWMADetector(alpha=0.3, threshold_sigma=2.0, warmup_samples=10)
    for _ in range(15):
        det.update(_TS, _SID, _CH, 0.0)
    result = None
    for _ in range(30):
        result = det.update(_TS, _SID, _CH, 500.0)
    assert result is not None
    assert result.severity == Severity.CRITICAL


def test_ewma_reset_clears_state() -> None:
    det = EWMADetector(warmup_samples=5)
    for _ in range(10):
        det.update(_TS, _SID, _CH, 100.0)
    det.reset()
    result = det.update(_TS, _SID, _CH, 0.0)
    assert result.severity == Severity.OK


def test_ewma_invalid_alpha() -> None:
    with pytest.raises(ValueError):
        EWMADetector(alpha=0.0)
    with pytest.raises(ValueError):
        EWMADetector(alpha=1.0)


def test_ewma_invalid_threshold() -> None:
    with pytest.raises(ValueError):
        EWMADetector(threshold_sigma=-1.0)


def test_ewma_invalid_warmup() -> None:
    with pytest.raises(ValueError):
        EWMADetector(warmup_samples=1)


# ---------------------------------------------------------------------------
# RollingZScoreDetector
# ---------------------------------------------------------------------------


def test_zscore_warmup() -> None:
    det = RollingZScoreDetector(window_size=10)
    result = det.update(_TS, _SID, _CH, 0.0)
    assert result.severity == Severity.OK


def test_zscore_ok_on_stable_signal() -> None:
    det = RollingZScoreDetector(window_size=30)
    import random
    rng = random.Random(42)
    result = None
    for _ in range(50):
        result = det.update(_TS, _SID, _CH, rng.gauss(0, 0.1))
    assert result is not None
    assert result.severity == Severity.OK


def test_zscore_detects_outlier() -> None:
    det = RollingZScoreDetector(window_size=30, warn_threshold=2.5, critical_threshold=3.5)
    for _ in range(30):
        det.update(_TS, _SID, _CH, 0.0)
    result = det.update(_TS, _SID, _CH, 1000.0)
    assert result.severity == Severity.CRITICAL


def test_zscore_warning_level() -> None:
    det = RollingZScoreDetector(window_size=30, warn_threshold=2.0, critical_threshold=5.0)
    import math
    for _ in range(30):
        det.update(_TS, _SID, _CH, 0.0)
    result = det.update(_TS, _SID, _CH, 3.0)  # will be a clear outlier in a near-zero window
    assert result.severity >= Severity.WARNING


def test_zscore_reset() -> None:
    det = RollingZScoreDetector(window_size=10)
    for _ in range(15):
        det.update(_TS, _SID, _CH, 5.0)
    det.reset()
    result = det.update(_TS, _SID, _CH, 5.0)
    assert result.severity == Severity.OK


def test_zscore_invalid_params() -> None:
    with pytest.raises(ValueError):
        RollingZScoreDetector(window_size=2)
    with pytest.raises(ValueError):
        RollingZScoreDetector(warn_threshold=3.0, critical_threshold=2.0)


def test_zscore_statistic_positive() -> None:
    det = RollingZScoreDetector(window_size=20)
    for _ in range(20):
        det.update(_TS, _SID, _CH, 0.0)
    result = det.update(_TS, _SID, _CH, 100.0)
    assert result.statistic >= 0
