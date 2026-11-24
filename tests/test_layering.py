"""Architecture guard for the three-tier layering (see docs/LAYERING.md).

Two invariants keep the **Core** tier (L0) adoptable by any node, in any
language, on a minimal install:

1. *Dependency floor* — the core packages import with only the three core
   distributions (pydantic, jsonschema, PyYAML). Transport bindings and heavy
   libraries are blocked in a subprocess to prove it.
2. *No upward imports* — core never imports a Profile (L1) or Extension (L2)
   package at module level. Function-level imports that already exist are
   recorded in ``KNOWN_UPWARD_IMPORTS`` as debt; the test is a ratchet, so a
   **new** one fails and a **removed** one must be deleted from the list.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
from collections import Counter
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "src" / "geonexus"

#: L0 — normative, conformance-tested, dependency-light.
CORE = {"geocard", "geomcp", "geonode", "review"}

#: Modules that live inside a core package but are transport bindings (L1).
CORE_EXEMPT_FILES = {"geomcp/http.py", "geomcp/client.py"}

#: Distributions a core import must never need.
NON_CORE_DISTS = [
    "httpx",
    "fastapi",
    "starlette",
    "uvicorn",
    "mcp",
    "jwt",
    "cryptography",
    "numpy",
    "rasterio",
    "shapely",
    "pyproj",
    "psycopg2",
    "neo4j",
]

#: Existing function-level imports from core into L1/L2 (file, target) → count.
#: Shrink this list; never grow it. Each entry is a candidate for an
#: injected interface (e.g. a ``RecipeResolver`` / ``Governance`` protocol).
KNOWN_UPWARD_IMPORTS: Counter[tuple[str, str]] = Counter(
    {
        ("geomcp/server.py", "recipe"): 4,
        ("geomcp/server.py", "registry"): 3,
        ("geomcp/server.py", "gaag"): 1,
        ("geomcp/server.py", "operations"): 1,
        ("geonode/node.py", "admission"): 2,
        ("geonode/node.py", "registry"): 1,
        ("geonode/runtime.py", "operations"): 1,
        ("geonode/skill.py", "operations"): 1,
    }
)


def _core_files() -> list[Path]:
    files: list[Path] = []
    for name in sorted(CORE):
        target = PKG / name
        files.extend(sorted(target.glob("*.py")) if target.is_dir() else [PKG / f"{name}.py"])
    return [f for f in files if f.relative_to(PKG).as_posix() not in CORE_EXEMPT_FILES]


def _upward_imports() -> tuple[Counter[tuple[str, str]], list[str]]:
    lazy: Counter[tuple[str, str]] = Counter()
    top_level: list[str] = []
    for path in _core_files():
        rel = path.relative_to(PKG).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module_level = {id(node) for node in tree.body}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            if node.level >= 2:
                target = node.module.split(".")[0]
            elif node.level == 0 and node.module.startswith("geonexus."):
                target = node.module.split(".")[1]
            else:
                continue
            if target in CORE:
                continue
            if id(node) in module_level:
                top_level.append(f"{rel}:{node.lineno} -> {target}")
            else:
                lazy[(rel, target)] += 1
    return lazy, top_level


def test_core_has_no_module_level_upward_imports() -> None:
    _, top_level = _upward_imports()
    assert not top_level, (
        "Core (L0) must not import Profile/Extension packages at module level:\n"
        + "\n".join(top_level)
    )


def test_core_upward_import_debt_only_shrinks() -> None:
    lazy, _ = _upward_imports()
    grown = {k: v for k, v in lazy.items() if v > KNOWN_UPWARD_IMPORTS.get(k, 0)}
    shrunk = {k: v for k, v in KNOWN_UPWARD_IMPORTS.items() if lazy.get(k, 0) < v}
    assert not grown, f"New core→L1/L2 imports (inject an interface instead): {grown}"
    assert not shrunk, f"Debt paid down — update KNOWN_UPWARD_IMPORTS: {shrunk}"


def test_core_imports_with_core_dependencies_only() -> None:
    script = textwrap.dedent(
        f"""
        import importlib.abc, sys
        BLOCKED = set({NON_CORE_DISTS!r})

        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in BLOCKED:
                    raise ImportError(f"core must not need {{name}}")
                return None

        sys.meta_path.insert(0, Block())
        for mod in list(sys.modules):
            if mod.split(".")[0] in BLOCKED:
                del sys.modules[mod]

        import geonexus.geocard, geonexus.geomcp, geonexus.geonode, geonexus.review
        from geonexus.geomcp import GeoMCPServer, build_request

        server = GeoMCPServer(name="core-only")
        caps = server._dispatcher.dispatch(build_request("geo.capabilities", {{}}, id=1))
        assert caps["result"]["protocol"] == "geomcp", caps
        # the manifest must not claim profiles whose dependencies are missing
        assert "federation/1.0" not in caps["result"]["conformance"], caps
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stderr
