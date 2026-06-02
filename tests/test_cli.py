"""Unit tests for CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from avsrs_drift_monitor.cli.commands import main
from avsrs_drift_monitor.simulator.telemetry import (
    DriftConfig,
    DriftType,
    TelemetrySimulator,
    write_simulation_to_sqlite,
)


@pytest.fixture()
def sim_db(tmp_path: Path) -> Path:
    cfg = DriftConfig(drift_type=DriftType.BIAS, magnitude=5.0, onset_fraction=0.4,
                      sensor_id="imu_0", channel="accel_x")
    sim = TelemetrySimulator(duration_s=30.0, drift_config=cfg, seed=0)
    return write_simulation_to_sqlite(sim.generate(), tmp_path / "sim.sqlite")


def test_simulate_command_exits_zero() -> None:
    runner = CliRunner()
    result = runner.invoke(main, [
        "simulate",
        "--duration", "10",
        "--drift-type", "bias",
        "--drift-magnitude", "5.0",
        "--seed", "0",
    ])
    assert result.exit_code == 0, result.output


def test_simulate_produces_critical_alerts() -> None:
    runner = CliRunner()
    result = runner.invoke(main, [
        "simulate",
        "--duration", "30",
        "--drift-type", "bias",
        "--drift-magnitude", "8.0",
        "--onset", "0.3",
        "--seed", "42",
    ])
    assert result.exit_code == 0
    assert "CRITICAL" in result.output


def test_simulate_writes_alert_file(tmp_path: Path) -> None:
    alert_file = str(tmp_path / "alerts.ndjson")
    runner = CliRunner()
    result = runner.invoke(main, [
        "simulate",
        "--duration", "20",
        "--drift-type", "sudden",
        "--drift-magnitude", "10.0",
        "--alert-file", alert_file,
        "--seed", "1",
    ])
    assert result.exit_code == 0
    lines = Path(alert_file).read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) > 0
    for line in lines:
        obj = json.loads(line)
        assert "level" in obj


def test_run_command(sim_db: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["run", "--db", str(sim_db)])
    # exit code 1 when critical alerts found, 0 otherwise — both acceptable
    assert result.exit_code in (0, 1), result.output
    assert "Scan complete" in result.output


def test_report_command_stdout(sim_db: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["report", "--db", str(sim_db)])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "alerts" in data
    assert "total_alerts" in data


def test_report_command_to_file(sim_db: Path, tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    runner = CliRunner()
    result = runner.invoke(main, ["report", "--db", str(sim_db), "--output", str(out)])
    assert result.exit_code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "alerts" in data


def test_version_flag() -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output
