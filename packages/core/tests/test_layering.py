"""The kernel must not depend on the full SDK, at import time or after.

The dependency direction is the whole point of the split: ``geonexus`` depends
on ``geonexus-core``, never the reverse. A stray ``import geonexus`` inside the
core would still pass every unit test (both packages are installed together in
development) and only fail for people who install the core alone — so it is
checked mechanically here.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap

BLOCK_AND_IMPORT = textwrap.dedent(
    """
    import importlib.abc
    import pkgutil
    import sys

    class Blocker(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name == "geonexus" or name.startswith("geonexus."):
                raise ImportError("geonexus_core must not import the full SDK: " + name)
            return None

    sys.meta_path.insert(0, Blocker())

    import geonexus_core

    stale = [m.name for m in pkgutil.walk_packages(geonexus_core.__path__, "geonexus_core.")]
    for name in stale:
        __import__(name)
    print("ok", len(stale))
    """
)


def test_core_imports_without_the_full_sdk() -> None:
    result = subprocess.run(
        [sys.executable, "-c", BLOCK_AND_IMPORT],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().startswith("ok")


def test_core_declares_no_full_sdk_dependency() -> None:
    from pathlib import Path

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    match = re.search(r"^dependencies\s*=\s*\[(.*?)\]", text, re.M | re.S)
    deps = re.findall(r'"([^"]+)"', match.group(1)) if match else []
    assert not any(d.split("[")[0].strip().lower() in {"geonexus", "geonexus-sdk"} for d in deps)
