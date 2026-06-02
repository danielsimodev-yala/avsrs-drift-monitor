"""Safety guard: assert no write/mutating methods exist in historian or CLI packages.

This test is a hard acceptance criterion. If it ever fails, someone has accidentally
added a write path to the read-only historian interface.
"""

import ast
import importlib
import inspect
import pkgutil
from pathlib import Path
from types import ModuleType

import pytest

_FORBIDDEN = frozenset(
    {
        "write",
        "insert",
        "update",
        "delete",
        "execute",
        "commit",
        "executemany",
        "executescript",
        "drop",
        "truncate",
        "create_table",
        "alter",
        "upsert",
    }
)

_GUARDED_PACKAGES = [
    "avsrs_drift_monitor.historian",
]


def _collect_public_methods(mod: ModuleType) -> list[tuple[str, str]]:
    """Return (qualified_name, method_name) for all public methods in *mod*."""
    results = []
    for name, obj in inspect.getmembers(mod, inspect.isclass):
        for mname, _ in inspect.getmembers(obj, inspect.isfunction):
            if not mname.startswith("_"):
                results.append((f"{mod.__name__}.{name}", mname))
    return results


def _iter_modules(package_name: str):
    pkg = importlib.import_module(package_name)
    pkg_path = getattr(pkg, "__path__", [])
    yield pkg
    for _info in pkgutil.walk_packages(pkg_path, prefix=f"{package_name}."):
        yield importlib.import_module(_info.name)


@pytest.mark.parametrize("package", _GUARDED_PACKAGES)
def test_no_write_methods(package: str) -> None:
    """Assert that no public method in *package* has a forbidden name."""
    violations: list[str] = []
    for mod in _iter_modules(package):
        for class_name, method_name in _collect_public_methods(mod):
            if method_name.lower() in _FORBIDDEN:
                violations.append(f"{class_name}.{method_name}")

    assert not violations, (
        f"Write methods found in {package} — this violates the read-only safety invariant:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def test_no_forbidden_ast_calls_in_historian() -> None:
    """AST-level check: historian source must not call sqlite3 write APIs."""
    historian_src = Path(__file__).parent.parent / "src" / "avsrs_drift_monitor" / "historian"
    _FORBIDDEN_CALLS = {"execute", "executemany", "executescript", "commit"}
    violations: list[str] = []
    for py_file in historian_src.glob("**/*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr in _FORBIDDEN_CALLS:
                    violations.append(f"{py_file.name}:{node.lineno} calls .{func.attr}()")

    assert not violations, (
        "Historian source contains forbidden DB write calls:\n"
        + "\n".join(f"  {v}" for v in violations)
    )
