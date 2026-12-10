"""Static architecture tests that keep backend and frontend layers decoupled.

Enforced import direction:

- ``common`` -> standard library only (no ``server``, ``client``, or Tkinter)
- ``server.py`` / ``server`` -> ``common`` only (no client code, no Tkinter)
- ``client.py`` / ``client`` -> never ``server``
- ``client.network`` -> no Tkinter or UI imports
- ``client.ui`` -> Tkinter + ``client.network`` interface + ``common.config``
  (never sockets, threads, or wire-protocol modules)

If one of these tests fails, a layer boundary was crossed somewhere in the
project. Fix the import instead of relaxing the boundary.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _module_names(path: Path) -> set[str]:
    """Return every module name imported by one Python source file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def _python_files(directory: Path) -> list[Path]:
    """Return all Python files under a directory, sorted for stable output."""
    return sorted(directory.rglob("*.py"))


def _imports_module(module: str, imported: set[str]) -> bool:
    """True when ``module`` (or one of its submodules) is imported."""
    return any(name == module or name.startswith(f"{module}.") for name in imported)


class ImportBoundaryTests(unittest.TestCase):
    def test_common_imports_only_the_standard_library(self) -> None:
        for path in _python_files(PROJECT_ROOT / "common"):
            imported = _module_names(path)
            for forbidden in ("server", "client", "tkinter"):
                with self.subTest(file=path.name, forbidden=forbidden):
                    self.assertFalse(
                        _imports_module(forbidden, imported),
                        f"{path.name} must not import {forbidden!r}",
                    )

    def test_server_never_imports_client_code_or_tkinter(self) -> None:
        paths = [PROJECT_ROOT / "server.py", *_python_files(PROJECT_ROOT / "server")]
        for path in paths:
            imported = _module_names(path)
            for forbidden in ("client", "tkinter"):
                with self.subTest(file=path.name, forbidden=forbidden):
                    self.assertFalse(
                        _imports_module(forbidden, imported),
                        f"{path.name} must not import {forbidden!r}",
                    )

    def test_client_transport_does_not_import_ui_or_tkinter(self) -> None:
        transport = PROJECT_ROOT / "client" / "network.py"
        if not transport.exists():
            self.skipTest("client/network.py is implemented in Phase 3.1")
        imported = _module_names(transport)
        for forbidden in ("tkinter", "client.ui"):
            with self.subTest(forbidden=forbidden):
                self.assertFalse(
                    _imports_module(forbidden, imported),
                    f"client/network.py must not import {forbidden!r}; "
                    "transport and UI must stay decoupled",
                )

    def test_client_never_imports_server_code(self) -> None:
        paths = [PROJECT_ROOT / "client.py", *_python_files(PROJECT_ROOT / "client")]
        for path in paths:
            imported = _module_names(path)
            with self.subTest(file=path.name):
                self.assertFalse(
                    _imports_module("server", imported),
                    f"{path.name} must not import server code",
                )

    def test_ui_does_not_use_transport_or_threading_directly(self) -> None:
        forbidden_modules = ("socket", "ssl", "selectors", "threading")
        forbidden_packages = ("common.protocol", "common.messages")
        for path in _python_files(PROJECT_ROOT / "client" / "ui"):
            imported = _module_names(path)
            for forbidden in forbidden_modules + forbidden_packages:
                with self.subTest(file=path.name, forbidden=forbidden):
                    self.assertFalse(
                        _imports_module(forbidden, imported),
                        f"{path.name} must not import {forbidden!r}; "
                        "use client.network events instead",
                    )


if __name__ == "__main__":
    unittest.main()
