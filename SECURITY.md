# Security Model

## Attack Surface

AVSRS Drift Monitor has a minimal attack surface:

- **No network listeners**: the process reads local files and writes to stdout/local files only.
- **No remote code execution paths**: no `eval`, `exec`, `__import__`, or dynamic attribute
  lookup on untrusted input anywhere in the codebase.
- **No authentication tokens or credentials**: the tool operates on local SQLite files with
  filesystem permissions.

## Input Trust Boundaries

| Input | Trust Level | Validation |
|-------|-------------|-----------|
| SQLite database path (CLI) | Operator-supplied | `click.Path(exists=True)`; resolved to absolute path; opened read-only |
| Sensor values from historian | Trusted (internal) | Floating-point; overflow handled by `max(..., 1e-12)` guards |
| Alert output file path | Operator-supplied | `pathlib.Path`; no shell interpolation |
| CLI flags | Operator-supplied | Validated by Click with explicit types and choices |

## Dependency Security

- Runtime dependencies: `numpy`, `click`, `rich`, `scipy` — all widely-used, actively maintained.
- No dependencies with known critical CVEs at time of release (verified via `pip-audit`).
- Minimum version bounds set in `pyproject.toml`; no unpinned `*` ranges.
- Dependabot or equivalent should be enabled on the repository to receive automated
  dependency-update PRs.

## What This Tool Does Not Do

- Does not accept remote input of any kind.
- Does not spawn subprocesses with operator-controlled arguments.
- Does not write to the historian database (read-only access enforced at OS level).
- Does not transmit telemetry data to any external service.

## Reporting Vulnerabilities

Please report security issues privately to the repository maintainer via GitHub's
**Security Advisories** feature (Settings > Security > Advisories > New advisory).
Do not open a public issue for security vulnerabilities.
