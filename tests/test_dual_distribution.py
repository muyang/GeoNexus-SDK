"""The two distributions come from one tree, so they must agree on the version.

They are released separately (``geonexus-core`` then ``geonexus-sdk``) but built
from the same commit; a mismatch means one of them was versioned by hand.

``tomllib`` is 3.11+, and this suite still runs on 3.10, so the two fields are
read with a small regex instead of pulling in a TOML dependency.
"""

from __future__ import annotations

import re
from pathlib import Path

import geonexus
import geonexus_core

ROOT = Path(__file__).resolve().parents[1]


def _version(path: Path) -> str:
    match = re.search(r'^version\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8"), re.M)
    assert match, f"no version in {path}"
    return match.group(1)


def _dependencies(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"^dependencies\s*=\s*\[(.*?)\]", text, re.M | re.S)
    return re.findall(r'"([^"]+)"', match.group(1)) if match else []


def test_both_pyprojects_agree() -> None:
    full = _version(ROOT / "pyproject.toml")
    core = _version(ROOT / "packages" / "core" / "pyproject.toml")
    assert full == core, f"pyproject versions drifted: geonexus-sdk={full} geonexus-core={core}"


def test_package_versions_match_their_pyprojects() -> None:
    assert geonexus.__version__ == _version(ROOT / "pyproject.toml")
    assert geonexus_core.__version__ == _version(ROOT / "packages" / "core" / "pyproject.toml")


def test_full_sdk_declares_the_core_dependency() -> None:
    deps = _dependencies(ROOT / "pyproject.toml")
    assert any(d.startswith("geonexus-core") for d in deps), deps
