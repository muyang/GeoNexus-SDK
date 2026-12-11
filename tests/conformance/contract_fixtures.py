"""Python implementations of the fixtures named in contracts/conformance/index.json.

Each fixture is described language-neutrally in the index; this module is the
SDK's reference build of it. Another implementation (e.g. the Java node)
builds equivalents from the same descriptions.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from geonexus.geocard import GeoCard, GeoCardBuilder
from geonexus.geonode import GeoNode

REPO = Path(__file__).resolve().parents[2]
RECIPE = REPO / "examples" / "case_studies" / "legacy" / "sdg_15_3_1" / "recipe.yaml"


def _ndvi_handler(params: dict[str, Any], context: Any) -> dict[str, Any]:
    if any("missing" in str(v) for v in params.values()):
        raise FileNotFoundError(f"input not found: {params}")
    return {"ndvi": "ndvi.tif", "mean": 0.42}


class _EchoBackend:
    """Model backend with one provider, 'echo', that returns the inputs."""

    provider_names = ("echo",)
    compute_gate = True

    def invoke_card(self, card: Any, inputs: dict, params: Any = None, timeout: float = 0):
        return SimpleNamespace(
            to_dict=lambda: {"status": "ok", "model": card.id, "outputs": inputs}
        )


def _reference(tmp: Path, **node_kwargs: Any) -> GeoNode:
    node = GeoNode(
        name="conformance-node", port=0, workdir=tmp, enable_plugins=False, **node_kwargs
    )
    node.register_geocard(
        GeoCardBuilder(
            id="amazon-ndvi-2015",
            type="data",
            name="Amazon NDVI 2015",
            description="Conformance reference asset.",
        )
        .spatial(bbox=[-73.9, -15.0, -44.0, 5.0], crs="EPSG:4326", resolution=10)
        .temporal(start="2015-01-01", end="2025-12-31")
        .capability("ndvi")
        .build()
    )
    node.register_geocard(
        GeoCard.model_validate(
            {
                "geocard_version": "1.0",
                "id": "toy-model",
                "type": "model",
                "name": "Toy model",
                "description": "Conformance model card.",
            }
        )
    )
    node.register_skill(
        "ndvi-analysis",
        handler=_ndvi_handler,
        description="NDVI from red/nir.",
        input_schema={"required": ["red", "nir"]},
    )
    return node


def _core_only(tmp: Path) -> GeoNode:
    node = _reference(tmp)
    # Rebuild the server with no extensions; keep the same registries and runtime.
    from geonexus.geomcp import GeoMCPServer

    node.server = GeoMCPServer(
        name=node.name,
        engine=node.runtime,
        geocard_registry=node.geocard_registry,
        skill_registry=node.skill_registry,
        builtin_extensions=False,
    )
    return node


def _recipe(tmp: Path) -> GeoNode:
    from geonexus.recipe import RecipeRegistry, load_recipe

    registry = RecipeRegistry()
    registry.register(load_recipe(RECIPE), provider_url="http://conformance-node")
    entry = registry.resolve("recipe://geonexus/sdg-15-3-1", approved_only=False)
    if getattr(entry, "status", "approved") != "approved":
        registry.approve(entry.recipe.id)
    return _reference(tmp, recipe_registry=registry)


def _model(tmp: Path) -> GeoNode:
    node = _reference(tmp)
    node.server.configure_extension("model", backend=_EchoBackend())
    return node


def _governance(tmp: Path, limits: Any) -> GeoNode:
    from geonexus.operations import NodeGovernance, QuotaLedger

    ledger = QuotaLedger(tmp / "quota.sqlite3")
    governance = NodeGovernance(ledger, tmp / "workspaces", limits=lambda context: limits)
    principals = {
        "alice-key": {
            "subject": "alice",
            "tenant": "t-alice",
            "scopes": ["geo:execute", "geo:read-results"],
        }
    }
    return _reference(tmp, governance=governance, api_key_principals=principals)


def _operations(tmp: Path) -> GeoNode:
    from geonexus.operations import TenantLimits

    return _governance(tmp, TenantLimits())


def _operations_exhausted(tmp: Path) -> GeoNode:
    from geonexus.operations import TenantLimits

    return _governance(tmp, TenantLimits(monthly_cpu_seconds=0.5, estimated_cpu_seconds=1.0))


def _operations_pending(tmp: Path) -> GeoNode:
    """A reservation left 'running' for alice/stuck-1, as after a crash mid-call."""
    from geonexus.geomcp.models import ExecuteParams
    from geonexus.operations import TenantLimits
    from geonexus.operations.identity import resolve_key
    from geonexus.operations.quota import fingerprint

    node = _operations(tmp)
    governance = node.server.governance
    context = resolve_key("alice-key", node.server.api_key_principals, node.server.api_keys)
    payload = ExecuteParams(
        skill="ndvi-analysis",
        geocards=["amazon-ndvi-2015"],
        params={"red": "red.tif", "nir": "nir.tif"},
        request_id="stuck-1",
    ).model_dump(mode="json")
    governance.ledger.reserve(
        context,
        "stuck-1",
        fingerprint({"method": "geo.execute", "params": payload}),
        TenantLimits(),
    )
    return node


def _contract_binding(tmp: Path) -> GeoNode:
    from geonexus.gaag import GAAGRegistry

    return _reference(tmp, gaag_registry=GAAGRegistry())


FIXTURES: dict[str, Callable[[Path], GeoNode]] = {
    "reference": _reference,
    "core-only": _core_only,
    "secured": lambda tmp: _reference(tmp, api_keys={"node-key"}),
    "recipe": _recipe,
    "model": _model,
    "operations": _operations,
    "operations-exhausted": _operations_exhausted,
    "operations-pending": _operations_pending,
    "contract-binding": _contract_binding,
}
