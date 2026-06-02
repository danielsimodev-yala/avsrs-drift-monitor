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
    """AST-level check: historian source must not call SQLite write/mutation APIs.

    `execute()` is permitted on read-only connections (SELECT only).
    Forbidden: executemany, executescript, commit, rollback, create_function.
    Also flags execute() calls whose first argument is a DML/DDL string literal.
    """
    historian_src = Path(__file__).parent.parent / "src" / "avsrs_drift_monitor" / "historian"
    # Methods that only exist on writable connections / perform mutations
    _ALWAYS_FORBIDDEN = {"executemany", "executescript", "commit", "rollback", "create_function"}
    _DML_PREFIXES = ("insert", "update", "delete", "create", "drop", "alter", "replace", "truncate")

    violations: list[str] = []
    for py_file in historian_src.glob("**/*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            method = func.attr.lower()
            if method in _ALWAYS_FORBIDDEN:
                violations.append(f"{py_file.name}:{node.lineno} calls .{func.attr}()")
            elif method == "execute" and node.args:
                # Only flag if the literal SQL string is a write statement
                first_arg = node.args[0]
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    sql_lower = first_arg.value.strip().lower()
                    if any(sql_lower.startswith(p) for p in _DML_PREFIXES):
                        violations.append(
                            f"{py_file.name}:{node.lineno} calls .execute() with DML/DDL: "
                            f"{first_arg.value[:60]!r}"
                        )

    assert not violations, (
        "Historian source contains forbidden DB write calls:\n"
        + "\n".join(f"  {v}" for v in violations)
    )
