"""1.2 capability manifest: conformance classes in ``geo.capabilities``.

See docs/LAYERING.md §5 (G3/G4). The manifest must be *truthful* (only claim
what this node can serve now), *additive* (legacy keys stay until 2.0) and
*complete* (every method and GeoNexus error code has exactly one owner).
"""

from __future__ import annotations

import pytest

from geonexus.geomcp import (
    CONFORMANCE_CLASSES,
    TIERS,
    GeoMCPServer,
    build_manifest,
    conforms_to,
    error_code_owner,
)
from geonexus.geomcp import protocol as P


def _caps(**kwargs: object) -> dict:
    return GeoMCPServer(name="t", **kwargs).capabilities()  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Completeness: one owner per method and per error code
# --------------------------------------------------------------------------- #
def test_every_geonexus_error_code_has_exactly_one_owner() -> None:
    codes = {
        name: value
        for name, value in vars(P).items()
        if name.isupper() and isinstance(value, int) and 2000 <= value < 3000
    }
    assert codes, "expected GeoNexus error codes in the protocol module"
    for name, code in codes.items():
        owners = [c.name for c in CONFORMANCE_CLASSES.values() if code in c.error_codes]
        assert len(owners) == 1, f"{name}={code} owned by {owners}"
    assert error_code_owner(P.CONTRACT_NOT_SATISFIED) == "core"
    assert error_code_owner(P.QUOTA_EXCEEDED) == "operations"
    assert error_code_owner(9999) is None


def test_every_dispatched_method_has_exactly_one_owner() -> None:
    methods = GeoMCPServer(name="t")._dispatcher.methods()
    for method in methods:
        owners = [c.name for c in CONFORMANCE_CLASSES.values() if method in c.methods]
        assert len(owners) == 1, f"{method} owned by {owners}"


def test_core_class_is_the_frozen_method_set() -> None:
    core = CONFORMANCE_CLASSES["core"]
    assert core.tier == "core" and core.stability == "stable"
    assert set(core.methods) == {"geo.capabilities", "geo.describe", "geo.execute", "geo.health"}
    assert all(c.tier in TIERS for c in CONFORMANCE_CLASSES.values())
    assert [c.name for c in CONFORMANCE_CLASSES.values() if c.tier == "core"] == ["core"]


# --------------------------------------------------------------------------- #
# Truthfulness: flags follow configuration
# --------------------------------------------------------------------------- #
def test_unconfigured_node_claims_only_what_it_can_serve() -> None:
    caps = _caps()
    classes = caps["conformance_classes"]
    assert "core/1.0" in caps["conformance"]
    for name in ("recipe", "model", "pushdown", "operations", "contract-binding"):
        assert classes[name]["enabled"] is False, name
        assert f"{name}/1.0" not in caps["conformance"]
    assert caps["security"] == {"write_auth": "none", "remote_writes": "loopback_only"}
    # every known class is listed, enabled or not, so clients see what exists
    assert set(classes) == set(CONFORMANCE_CLASSES)


def test_configuration_turns_classes_on() -> None:
    caps = _caps(
        registry_url="http://registry.invalid",
        recipe_registry=object(),
        model_backend=object(),
        gaag_registry=object(),
        api_keys={"k"},
    )
    for claim in ("pushdown/1.0", "recipe/1.0", "model/1.0", "contract-binding/1.0"):
        assert claim in caps["conformance"]
    assert caps["security"] == {"write_auth": "required", "remote_writes": "authenticated"}
    assert caps["conformance_classes"]["contract-binding"]["stability"] == "experimental"


def test_legacy_keys_are_preserved() -> None:
    caps = _caps()
    for key in ("v2", "model_invocation", "recipe_planning", "operations", "methods"):
        assert key in caps
    # the legacy block keeps its historic (unconditional) values until 2.0
    assert caps["v2"]["pushdown"] is True


def test_build_manifest_rejects_unknown_class_names() -> None:
    with pytest.raises(ValueError, match="unknown conformance classes"):
        build_manifest({"recipes": True}, write_auth=False)
    assert build_manifest({}, write_auth=False)["conformance"] == ["core/1.0"]


# --------------------------------------------------------------------------- #
# Client-side negotiation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "requirement,expected",
    [
        ("core", True),
        ("core/1.0", True),
        ("core/1.3", False),  # newer minor than claimed
        ("core/2.0", False),  # different major
        ("recipe", True),
        ("model", False),
        ("nonexistent/1.0", False),
    ],
)
def test_conforms_to_version_rules(requirement: str, expected: bool) -> None:
    caps = {"protocol": "geomcp", "conformance": ["core/1.0", "recipe/1.2", 7, "bad/x"]}
    assert conforms_to(caps, requirement) is expected


def test_conforms_to_reads_legacy_nodes() -> None:
    legacy = {
        "protocol": "geomcp",
        "v2": {"contract_binding": False, "pushdown": True, "federation": True},
        "model_invocation": {"enabled": True},
        "recipe_planning": {"enabled": False},
        "operations": {"enabled": False},
    }
    assert conforms_to(legacy, "core/1.0")
    assert conforms_to(legacy, "model/1.0")
    assert not conforms_to(legacy, "recipe")
    assert not conforms_to(legacy, "model/1.1")  # legacy implies exactly 1.0
    assert not conforms_to({}, "core")


def test_client_conforms_to_over_http() -> None:
    from fastapi.testclient import TestClient

    from geonexus.geomcp import GeoMCPClient

    server = GeoMCPServer(name="t", recipe_registry=object())
    with TestClient(server.create_app()) as http:
        client = GeoMCPClient("http://testserver", client=http)
        assert client.conforms_to("recipe/1.0")
        assert not client.conforms_to("model")
