"""GeoMCP extension point (docs/LAYERING.md G2/G7).

Every Profile/Extension feature is a ``GeoMCPExtension``: built-ins load
lazily from import strings, third-party ones attach via ``extensions=`` or the
``geonexus.extensions`` entry-point group, and the deprecated constructor
arguments still work but warn.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from geonexus.geocard import GeoCardBuilder
from geonexus.geomcp import (
    BUILTIN_EXTENSIONS,
    ConformanceClass,
    ExecutionState,
    ExtensionError,
    GeoMCPExtension,
    GeoMCPServer,
    build_request,
    load_extensions,
)


def _rpc(server: GeoMCPServer, method: str, params: dict | None = None) -> dict:
    return server._dispatcher.dispatch(build_request(method, params or {}, id="t"))


def _server_with_echo(**kwargs: Any) -> GeoMCPServer:
    server = GeoMCPServer(name="ext", **kwargs)
    server.register_tool("echo", lambda p: {"echo": p})
    return server


# --------------------------------------------------------------------------- #
# Built-ins
# --------------------------------------------------------------------------- #
def test_builtins_load_lazily_and_report_status() -> None:
    server = GeoMCPServer(name="lazy")
    assert server.extension_status == {}  # nothing imported at construction
    assert server.extension("recipe") is not None
    assert server.extension_status["recipe"]["status"] == "loaded"
    server.extensions()  # loads every built-in
    assert set(server.health()["extensions"]) == set(BUILTIN_EXTENSIONS)


def test_builtin_extensions_can_be_disabled() -> None:
    server = GeoMCPServer(name="bare", builtin_extensions=False)
    caps = server.capabilities()
    assert caps["conformance"] == ["core/1.0"]
    assert "geo.plan" not in caps["methods"]
    assert _rpc(server, "geo.plan", {"recipe": "x", "run_id": "r"})["error"]["code"] == -32601
    # a request field owned by an absent class is an explicit error, not ignored
    resp = _rpc(server, "geo.execute", {"skill": "s", "federated_sources": ["http://r#c"]})
    assert resp["error"]["code"] == 2009
    assert resp["error"]["data"]["reason"] == "federation_not_available"


def test_unknown_builtin_name_is_rejected() -> None:
    with pytest.raises(ExtensionError):
        GeoMCPServer(builtin_extensions=["recipes"])


def test_unloadable_builtin_is_unavailable_not_fatal(monkeypatch) -> None:
    import geonexus.geomcp.server as server_mod

    monkeypatch.setitem(server_mod.BUILTIN_EXTENSIONS, "model", "geonexus.nope:Missing")
    server = GeoMCPServer(name="partial")
    assert server.extension("model") is None
    assert server.extension_status["model"]["status"] == "unavailable"
    resp = _rpc(server, "geo.invoke", {"model": "m"})
    assert resp["error"]["code"] == 2004
    assert resp["error"]["data"]["reason"] == "model_backend_not_configured"
    assert "model/1.0" not in server.capabilities()["conformance"]


def test_configure_extension_drives_attributes_and_manifest() -> None:
    server = GeoMCPServer(name="cfg")
    server.configure_extension("pushdown", registry_url="http://registry.invalid")
    assert server.registry_url == "http://registry.invalid"
    assert "pushdown/1.0" in server.capabilities()["conformance"]
    server.set_registry(None)
    assert "pushdown/1.0" not in server.capabilities()["conformance"]
    with pytest.raises(ExtensionError, match="unknown option"):
        server.configure_extension("recipe", catalogue=object())


def test_deprecated_constructor_arguments_still_work() -> None:
    sentinel = object()
    with pytest.deprecated_call(match="configure_extension"):
        server = GeoMCPServer(name="old", recipe_registry=sentinel, registry_url="http://r")
    assert server.recipe_registry is sentinel
    assert server.extension("recipe").registry is sentinel  # type: ignore[union-attr]
    assert server.registry_url == "http://r"


# --------------------------------------------------------------------------- #
# Third-party extensions
# --------------------------------------------------------------------------- #
class _Stamp(GeoMCPExtension):
    """A vendor extension: adds a method, annotates results, wraps calls."""

    name = "x-stamp"
    options = ("label",)
    label: Any = None

    def __init__(self, **options: Any) -> None:
        self.calls: list[str] = []
        super().__init__(**options)

    def conformance_class(self) -> ConformanceClass:
        return ConformanceClass(
            "x-stamp",
            "0.1",
            "extension",
            "experimental",
            "Stamps results.",
            methods=("x-stamp.ping",),
            error_codes=(2901,),
        )

    def methods(self) -> dict[str, Any]:
        return {"x-stamp.ping": lambda params: {"pong": self.label}}

    def wrap(self, method, params, call):
        self.calls.append(method)
        return call(params)

    def admit(self, params, state: ExecutionState):
        state.annotations["stamp"] = self.label
        return None


def test_third_party_extension_adds_method_hooks_and_manifest_entry() -> None:
    ext = _Stamp(label="L")
    server = _server_with_echo(extensions=[ext])
    assert _rpc(server, "x-stamp.ping")["result"] == {"pong": "L"}
    result = _rpc(server, "geo.execute", {"skill": "echo", "params": {"a": 1}})["result"]
    assert result["stamp"] == "L"
    assert ext.calls == ["geo.execute"]
    caps = server.capabilities()
    assert "x-stamp/0.1" in caps["conformance"]
    assert caps["conformance_classes"]["x-stamp"]["tier"] == "extension"
    assert "x-stamp.ping" in caps["methods"]


@pytest.mark.parametrize(
    "bad",
    [
        ConformanceClass("x-bad", "1.0", "profile", "stable", "tier"),
        ConformanceClass("x-bad", "1.0", "extension", "stable", "m", methods=("geo.bad",)),
        ConformanceClass("x-bad", "1.0", "extension", "stable", "c", error_codes=(2005,)),
        ConformanceClass("recipe", "9.0", "extension", "stable", "shadowing a built-in"),
    ],
)
def test_third_party_rules_are_enforced(bad: ConformanceClass) -> None:
    class Bad(GeoMCPExtension):
        name = bad.name

        def conformance_class(self) -> ConformanceClass:
            return bad

    with pytest.raises(ExtensionError):
        GeoMCPServer(extensions=[Bad()])


def test_builtin_can_be_replaced_by_a_preconfigured_instance() -> None:
    from geonexus.recipe.extension import RecipeExtension

    sentinel = object()
    server = GeoMCPServer(extensions=[RecipeExtension(registry=sentinel)])
    assert server.recipe_registry is sentinel


def test_entry_point_extensions_are_isolated() -> None:
    good = SimpleNamespace(name="x-stamp", value="tests:_Stamp", load=lambda: _Stamp)

    def boom() -> type:
        raise ImportError("missing dependency")

    broken = SimpleNamespace(name="x-broken", value="pkg:Broken", load=boom)
    not_ext = SimpleNamespace(name="x-other", value="pkg:obj", load=lambda: object)
    server = GeoMCPServer(name="ep")
    report = load_extensions(server, [good, broken, not_ext])
    assert [r["status"] for r in report] == ["loaded", "failed", "failed"]
    assert "missing dependency" in report[1]["error"]
    assert server.extension("x-stamp") is not None


def test_geonode_exposes_extension_status() -> None:
    from geonexus.geonode import GeoNode

    node = GeoNode(name="n", port=0, enable_plugins=False)
    assert node.extension_status == []
    card = (
        GeoCardBuilder(id="c", type="data", name="C", description="d")
        .spatial(bbox=[0, 0, 1, 1], crs="EPSG:4326")
        .build()
    )
    node.register_geocard(card)
    assert "pushdown" in node.server.health()["extensions"] or node.server.extension("pushdown")
