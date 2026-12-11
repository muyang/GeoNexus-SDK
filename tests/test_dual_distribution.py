"""The two distributions come from one tree, so they must agree on the version.

They are released separately (``geonexus-core`` then ``geonexus-sdk``) but built
from the same commit; a mismatch means one of them was versioned by hand.
"""

from __future__ import annotations

from pathlib import Path

import tomllib

import geonexus
import geonexus_core

ROOT = Path(__file__).resolve().parents[1]


def _version(path: Path) -> str:
    return tomllib.loads(path.read_text())["project"]["version"]


def test_both_pyprojects_agree() -> None:
    full = _version(ROOT / "pyproject.toml")
    core = _version(ROOT / "packages" / "core" / "pyproject.toml")
    assert full == core, f"pyproject versions drifted: geonexus-sdk={full} geonexus-core={core}"


def test_package_versions_match_their_pyprojects() -> None:
    assert geonexus.__version__ == _version(ROOT / "pyproject.toml")
    assert geonexus_core.__version__ == _version(ROOT / "packages" / "core" / "pyproject.toml")


def test_full_sdk_declares_the_core_dependency() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    deps = [d.split(";")[0].strip() for d in data["project"]["dependencies"]]
    assert any(d.startswith("geonexus-core") for d in deps), deps
