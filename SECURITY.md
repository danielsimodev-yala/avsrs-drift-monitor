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
| SQLite database path (CLI) | Operator-supplied | `click.Path(exists=True)`; resolved to absolute path; percent-encoded before URI construction to prevent URI injection; opened with `mode=ro` (OS-level read-only) |
| Sensor values from historian | Untrusted (external DB) | Float only; `_MAX_QUERY_ROWS=50 000` row cap; `_MAX_FIELD_LEN=256` byte cap on string fields |
| Alert output file path | Operator-supplied | `click.Path(dir_okay=False, writable=True)` — rejects directories |
| CLI flags | Operator-supplied | Validated by Click with explicit types and choices |

## Hardening Controls

| Control | Location | What it prevents |
|---------|----------|-----------------|
| SQLite URI percent-encoding | `sqlite_reader.py` | `?`/`#` in path bypassing `mode=ro` |
| `_MAX_QUERY_ROWS = 50 000` | `sqlite_reader.py` | OOM from crafted DB with millions of rows |
| `_MAX_LIST_ROWS = 1 000` | `sqlite_reader.py` | OOM from crafted sensor/channel enumeration |
| `_MAX_FIELD_LEN = 256` | `sqlite_reader.py` | Memory exhaustion + output injection via oversized strings |
| `isinstance` check with `TypeError` (not `assert`) | `cli/commands.py` | `assert` is stripped under `python -O`; the check must survive optimized builds |
| `click.Path(dir_okay=False, writable=True)` on output paths | `cli/commands.py` | Directory confusion; prevents treating a directory as an output file |
| Read-only historian API (no write methods) | `historian/` | Accidental control-path write-back |
| AST safety guard test | `tests/test_safety_guard.py` | Catches DML/DDL introduced into historian source at test time |
| `permissions: read-all` in CI | `.github/workflows/ci.yml` | Limits `GITHUB_TOKEN` blast radius on a compromised runner |
| `pip-audit --strict` in CI | `.github/workflows/ci.yml` | Blocks merges that introduce known CVEs in dependencies |
| Dependabot (pip + actions) | `.github/dependabot.yml` | Automated weekly PRs for dependency and action version bumps |

## Dependency Security

- Runtime dependencies: `numpy`, `click`, `rich`, `scipy` — all widely-used, actively maintained.
- `pip-audit --strict` runs in every CI build; a known CVE blocks the check.
- Minimum version bounds set in `pyproject.toml`; no unpinned `*` ranges.
- Dependabot is configured to open weekly PRs for both pip packages and GitHub Actions.

## What This Tool Does Not Do

- Does not accept remote input of any kind.
- Does not spawn subprocesses with operator-controlled arguments.
- Does not write to the historian database (read-only access enforced at OS level and by API design).
- Does not transmit telemetry data to any external service.
- Does not actuate any vehicle system — alerts are advisory only.

## Reporting Vulnerabilities

Please report security issues privately to the repository maintainer via GitHub's
**Security Advisories** feature (Settings > Security > Advisories > New advisory).
Do not open a public issue for security vulnerabilities.
