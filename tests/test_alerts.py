"""Unit tests for alert model and sinks."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from avsrs_drift_monitor.alerts.model import Alert, AlertLevel
from avsrs_drift_monitor.alerts.sinks import CallbackSink, ConsoleSink, FileSink, MultiSink
from avsrs_drift_monitor.detectors.base import DetectionResult, Severity

_TS = datetime(2024, 1, 1, tzinfo=timezone.utc)


def _make_result(sev: Severity = Severity.CRITICAL) -> DetectionResult:
    return DetectionResult(
        timestamp=_TS,
        sensor_id="imu_0",
        channel="accel_x",
        severity=sev,
        statistic=4.2,
        threshold=3.0,
        message="test alert",
    )


def test_alert_from_detection() -> None:
    result = _make_result()
    alert = Alert.from_detection(result, detector="ewma")
    assert alert.level == AlertLevel.CRITICAL
    assert alert.sensor_id == "imu_0"
    assert alert.detector == "ewma"
    assert isinstance(alert.id, UUID)


def test_alert_to_dict() -> None:
    alert = Alert.from_detection(_make_result())
    d = alert.to_dict()
    assert d["level"] == "CRITICAL"
    assert d["sensor_id"] == "imu_0"
    assert "raised_at" in d
    json.dumps(d)  # must be JSON-serialisable


def test_alert_is_actionable() -> None:
    warn = Alert.from_detection(_make_result(Severity.WARNING))
    ok = Alert.from_detection(_make_result(Severity.OK))
    assert warn.is_actionable
    assert not ok.is_actionable


def test_alert_level_ordering() -> None:
    assert AlertLevel.CRITICAL > AlertLevel.WARNING > AlertLevel.INFO > AlertLevel.OK


def test_callback_sink_receives_alert() -> None:
    received: list[Alert] = []
    sink = CallbackSink(received.append, min_level=AlertLevel.OK)
    alert = Alert.from_detection(_make_result())
    sink.emit(alert)
    assert len(received) == 1
    assert received[0] is alert


def test_callback_sink_filters_below_min() -> None:
    received: list[Alert] = []
    sink = CallbackSink(received.append, min_level=AlertLevel.CRITICAL)
    sink.emit(Alert.from_detection(_make_result(Severity.INFO)))
    assert len(received) == 0


def test_console_sink_no_crash() -> None:
    sink = ConsoleSink(min_level=AlertLevel.OK)
    sink.emit(Alert.from_detection(_make_result(Severity.CRITICAL)))
    sink.emit(Alert.from_detection(_make_result(Severity.WARNING)))
    sink.emit(Alert.from_detection(_make_result(Severity.OK)))


def test_file_sink_writes_ndjson(tmp_path: Path) -> None:
    out = tmp_path / "alerts.ndjson"
    sink = FileSink(out, min_level=AlertLevel.OK)
    sink.emit(Alert.from_detection(_make_result(Severity.CRITICAL)))
    sink.emit(Alert.from_detection(_make_result(Severity.WARNING)))
    sink.close()

    lines = out.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        obj = json.loads(line)
        assert "id" in obj
        assert "level" in obj


def test_multi_sink_fans_out() -> None:
    received_a: list[Alert] = []
    received_b: list[Alert] = []
    multi = MultiSink(
        CallbackSink(received_a.append),
        CallbackSink(received_b.append),
    )
    multi.emit(Alert.from_detection(_make_result()))
    assert len(received_a) == 1
    assert len(received_b) == 1


def test_multi_sink_close_calls_all() -> None:
    closed: list[str] = []

    class _TrackClose(CallbackSink):
        def __init__(self, name: str) -> None:
            super().__init__(lambda a: None)
            self._name = name

        def close(self) -> None:
            closed.append(self._name)

    multi = MultiSink(_TrackClose("a"), _TrackClose("b"))
    multi.close()
    assert sorted(closed) == ["a", "b"]
