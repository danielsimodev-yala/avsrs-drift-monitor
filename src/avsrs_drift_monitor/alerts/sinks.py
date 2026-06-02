"""Alert sinks — destinations for advisory alerts."""

from __future__ import annotations

import abc
import json
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from rich.console import Console
from rich.text import Text

from avsrs_drift_monitor.alerts.model import Alert, AlertLevel

_LEVEL_STYLES: dict[AlertLevel, str] = {
    AlertLevel.OK: "green",
    AlertLevel.INFO: "cyan",
    AlertLevel.WARNING: "yellow",
    AlertLevel.CRITICAL: "bold red",
}


class AlertSink(abc.ABC):
    """Abstract alert destination."""

    @abc.abstractmethod
    def emit(self, alert: Alert) -> None:
        """Process one alert."""

    def close(self) -> None:  # noqa: B027
        """Release resources. Override as needed."""


class ConsoleSink(AlertSink):
    """Pretty-prints alerts to the terminal via Rich."""

    def __init__(self, min_level: AlertLevel = AlertLevel.INFO) -> None:
        self.min_level = min_level
        self._console = Console(highlight=False)

    def emit(self, alert: Alert) -> None:
        if alert.level < self.min_level:
            return
        style = _LEVEL_STYLES.get(alert.level, "white")
        ts = alert.raised_at.strftime("%H:%M:%S.%f")[:-3]
        line = Text()
        line.append(f"[{ts}] ", style="dim")
        line.append(f"[{alert.level.name:8s}] ", style=style)
        line.append(f"{alert.sensor_id}/{alert.channel} ", style="bold")
        line.append(f"| z={alert.statistic:.2f} | ", style="dim")
        line.append(alert.message)
        self._console.print(line)


class FileSink(AlertSink):
    """Appends alerts as newline-delimited JSON to a file."""

    def __init__(self, path: str | Path, min_level: AlertLevel = AlertLevel.WARNING) -> None:
        self.path = Path(path)
        self.min_level = min_level
        self._fh: TextIO = self.path.open("a", encoding="utf-8")

    def emit(self, alert: Alert) -> None:
        if alert.level < self.min_level:
            return
        self._fh.write(json.dumps(alert.to_dict()) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()


class CallbackSink(AlertSink):
    """Calls a user-provided function for each alert."""

    def __init__(
        self,
        callback: Callable[[Alert], None],
        min_level: AlertLevel = AlertLevel.OK,
    ) -> None:
        self._callback = callback
        self.min_level = min_level

    def emit(self, alert: Alert) -> None:
        if alert.level >= self.min_level:
            self._callback(alert)


class MultiSink(AlertSink):
    """Fan-out to multiple sinks."""

    def __init__(self, *sinks: AlertSink) -> None:
        self._sinks = list(sinks)

    def emit(self, alert: Alert) -> None:
        for sink in self._sinks:
            sink.emit(alert)

    def close(self) -> None:
        for sink in self._sinks:
            sink.close()
