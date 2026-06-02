"""CLI commands: simulate, run, report."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import click
from rich.console import Console

from avsrs_drift_monitor.alerts.model import Alert, AlertLevel
from avsrs_drift_monitor.alerts.sinks import ConsoleSink, FileSink, MultiSink
from avsrs_drift_monitor.detectors.ewma import EWMADetector
from avsrs_drift_monitor.detectors.zscore import RollingZScoreDetector
from avsrs_drift_monitor.historian.base import TelemetryRecord
from avsrs_drift_monitor.historian.sqlite_reader import SqliteHistorian
from avsrs_drift_monitor.simulator.telemetry import (
    DriftConfig,
    DriftType,
    TelemetrySimulator,
    write_simulation_to_sqlite,
)

_console = Console()


@click.group()
@click.version_option()
def main() -> None:
    """AVSRS Drift Monitor - advisory drift detection for AV sensor telemetry."""


# ---------------------------------------------------------------------------
# simulate
# ---------------------------------------------------------------------------


@main.command()
@click.option("--duration", default=120.0, show_default=True, help="Simulation duration (s).")
@click.option(
    "--drift-type",
    type=click.Choice([d.value for d in DriftType]),
    default=DriftType.BIAS.value,
    show_default=True,
)
@click.option("--drift-magnitude", default=5.0, show_default=True, help="Drift magnitude (sigma).")
@click.option("--onset", default=0.5, show_default=True, help="Drift onset as fraction of total.")
@click.option("--sensor-id", default="imu_0", show_default=True)
@click.option("--channel", default="accel_x", show_default=True)
@click.option("--seed", default=42, show_default=True, help="RNG seed.")
@click.option(
    "--output-db", default=None,
    type=click.Path(dir_okay=False, writable=True),
    help="Write simulation SQLite to this path.",
)
@click.option(
    "--alert-file", default=None,
    type=click.Path(dir_okay=False, writable=True),
    help="Write CRITICAL/WARNING alerts as NDJSON to this file.",
)
def simulate(
    duration: float,
    drift_type: str,
    drift_magnitude: float,
    onset: float,
    sensor_id: str,
    channel: str,
    seed: int,
    output_db: str | None,
    alert_file: str | None,
) -> None:
    """Generate synthetic telemetry with injected drift and run drift detection."""
    drift_cfg = DriftConfig(
        drift_type=DriftType(drift_type),
        magnitude=drift_magnitude,
        onset_fraction=onset,
        sensor_id=sensor_id,
        channel=channel,
    )
    sim = TelemetrySimulator(duration_s=duration, drift_config=drift_cfg, seed=seed)
    _console.print(
        f"[cyan]Simulating {duration}s of telemetry "
        f"({drift_type} drift @ {onset*100:.0f}%, magnitude={drift_magnitude}s) ...[/cyan]"
    )
    records = sim.generate()

    if output_db:
        db_path = write_simulation_to_sqlite(records, output_db)
    else:
        db_path = write_simulation_to_sqlite(records)
    _console.print(f"[dim]Simulation written to: {db_path}[/dim]")

    sinks = _build_sinks(alert_file)
    alerts = _run_detection_on_records(records, sensor_id, channel, sinks)

    criticals = [a for a in alerts if a.level >= AlertLevel.CRITICAL]
    _console.print(
        f"\n[bold]Done.[/bold] "
        f"Total samples: {len(records)} | "
        f"Alerts: {len(alerts)} | "
        f"CRITICAL: {len(criticals)}"
    )
    if criticals:
        _console.print("[bold red]CRITICAL drift detected — see alerts above.[/bold red]")
    sinks.close()
    if not criticals and drift_type != DriftType.NONE.value:
        _console.print(
            "[yellow]Warning: no CRITICAL alerts with drift injected. "
            "Consider increasing magnitude.[/yellow]"
        )


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------


@main.command()
@click.option("--db", required=True, type=click.Path(exists=True), help="Path to historian SQLite.")
@click.option("--sensor", default=None, help="Sensor ID to monitor (default: all).")
@click.option("--channel", default=None, help="Channel to monitor (default: all).")
@click.option(
    "--alert-file", default=None,
    type=click.Path(dir_okay=False, writable=True),
    help="Write alerts as NDJSON to this file.",
)
@click.option(
    "--min-level", default="WARNING",
    type=click.Choice(["OK", "INFO", "WARNING", "CRITICAL"]),
)
def run(
    db: str,
    sensor: str | None,
    channel: str | None,
    alert_file: str | None,
    min_level: str,
) -> None:
    """Run drift detection against a recorded SQLite historian."""
    with SqliteHistorian(db) as historian:
        sensors = [sensor] if sensor else historian.list_sensors()
        sinks = _build_sinks(alert_file, AlertLevel[min_level])

        total_alerts = 0
        total_critical = 0
        for sid in sensors:
            channels = [channel] if channel else historian.list_channels(sid)
            for ch in channels:
                latest = historian.get_latest(sid, ch)
                if latest is None:
                    continue
                # Use full history for offline analysis
                records_all = historian.query(
                    sid, ch,
                    start=datetime(2000, 1, 1, tzinfo=UTC),
                    end=datetime(2100, 1, 1, tzinfo=UTC),
                )
                alerts = _run_detection_on_records(records_all, sid, ch, sinks)
                criticals = [a for a in alerts if a.level >= AlertLevel.CRITICAL]
                total_alerts += len(alerts)
                total_critical += len(criticals)

        _console.print(
            f"\n[bold]Scan complete.[/bold] "
            f"Total alerts: {total_alerts} | CRITICAL: {total_critical}"
        )
        sinks.close()
    sys.exit(1 if total_critical else 0)


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------


@main.command()
@click.option("--db", required=True, type=click.Path(exists=True), help="Path to historian SQLite.")
@click.option(
    "--output", default=None,
    type=click.Path(dir_okay=False, writable=True),
    help="Output JSON file (default: stdout).",
)
@click.option(
    "--min-level", default="WARNING",
    type=click.Choice(["OK", "INFO", "WARNING", "CRITICAL"]),
)
def report(db: str, output: str | None, min_level: str) -> None:
    """Generate a JSON drift report from a historian database."""
    min_lv = AlertLevel[min_level]
    collected: list[dict[str, object]] = []

    def _collect(alert: Alert) -> None:
        if alert.level >= min_lv:
            collected.append(alert.to_dict())

    from avsrs_drift_monitor.alerts.sinks import CallbackSink

    sink = CallbackSink(_collect, min_level=min_lv)

    with SqliteHistorian(db) as historian:
        for sid in historian.list_sensors():
            for ch in historian.list_channels(sid):
                records_all = historian.query(
                    sid, ch,
                    start=datetime(2000, 1, 1, tzinfo=UTC),
                    end=datetime(2100, 1, 1, tzinfo=UTC),
                )
                _run_detection_on_records(records_all, sid, ch, sink)

    payload = {
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "db": str(db),
        "min_level": min_level,
        "total_alerts": len(collected),
        "alerts": collected,
    }
    json_str = json.dumps(payload, indent=2)
    if output:
        Path(output).write_text(json_str, encoding="utf-8")
        _console.print(f"[green]Report written to {output}[/green]")
    else:
        click.echo(json_str)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _build_sinks(alert_file: str | None, min_level: AlertLevel = AlertLevel.INFO) -> MultiSink:
    console_sink = ConsoleSink(min_level=min_level)
    if alert_file:
        return MultiSink(console_sink, FileSink(alert_file, min_level=AlertLevel.WARNING))
    return MultiSink(console_sink)


def _run_detection_on_records(
    records: list[TelemetryRecord],
    sensor_id: str,
    channel: str,
    sink: object,
) -> list[Alert]:
    from avsrs_drift_monitor.alerts.sinks import AlertSink

    if not isinstance(sink, AlertSink):
        raise TypeError(f"Expected AlertSink, got {type(sink).__name__}")

    ewma = EWMADetector(alpha=0.1, threshold_sigma=3.0, warmup_samples=30)
    zscore = RollingZScoreDetector(window_size=60, warn_threshold=2.5, critical_threshold=3.5)

    alerts: list[Alert] = []
    filtered = [r for r in records if r.sensor_id == sensor_id and r.channel == channel]

    for rec in filtered:
        for detector, name in [(ewma, "ewma"), (zscore, "zscore")]:
            result = detector.update(rec.timestamp, rec.sensor_id, rec.channel, rec.value)
            if result.severity.value > 0:
                alert = Alert.from_detection(result, detector=name)
                sink.emit(alert)
                alerts.append(alert)
    return alerts
