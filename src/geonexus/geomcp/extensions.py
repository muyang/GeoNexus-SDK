"""GeoMCP extension point (see docs/LAYERING.md, G2/G7).

Every non-core feature of a GeoMCP node (Profiles L1 and Extensions L2) is a
:class:`GeoMCPExtension` attached to the server. The Core server only runs
the hooks; it never imports a profile package. Built-in features are found by
**import string** (:data:`BUILTIN_EXTENSIONS`), third-party ones through the
``geonexus.extensions`` entry-point group. Both are loaded lazily, and one that
cannot be imported (missing extra) is reported as unavailable instead of
breaking the node.

Hooks, in the order the server calls them for ``geo.execute``::

    wrap(method)        around the whole call (quota, identity)
      route(params)     before card resolution; may answer instead (delegation)
      resolve(state)    add cards / provenance (federation)
      -- core contract gate on every resolved card --
      admit(state)      may answer instead (pushdown) or reject (contract binding)
      -- core runs the skill --
    state.annotations   merged into the result

This module is part of the Core: standard library only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import import_module
from typing import TYPE_CHECKING, Any, ClassVar

from .conformance import CONFORMANCE_CLASSES, ConformanceClass, validate_third_party_class

if TYPE_CHECKING:
    from geonexus_core.geocard.model import GeoCard

    from geonexus_core.geomcp.models import ExecuteParams

    from .server import GeoMCPServer

logger = logging.getLogger(__name__)

#: Entry-point group for third-party extensions (``name = "pkg.module:Class"``).
EXTENSION_ENTRY_POINT_GROUP = "geonexus.extensions"

#: Built-in extensions, installed on every server unless disabled. Import
#: strings, not imports: Core must stay importable without these packages.
BUILTIN_EXTENSIONS: dict[str, str] = {
    "recipe": "geonexus.recipe.extension:RecipeExtension",
    "model": "geonexus.model.extension:ModelExtension",
    "pushdown": "geonexus.federation.extension:PushdownExtension",
    "federation": "geonexus.federation.extension:FederationExtension",
    "contract-binding": "geonexus.gaag.extension:ContractBindingExtension",
    "operations": "geonexus.operations.extension:OperationsExtension",
}

Handler = Callable[[dict[str, Any]], dict[str, Any]]


class ExtensionError(Exception):
    """An extension could not be loaded, configured or attached."""


@dataclass
class ExecutionState:
    """Per-request state shared by the ``geo.execute`` hooks."""

    cards: list[GeoCard]
    #: card id → owning node URL, for cards resolved outside this node.
    owners: dict[str, str] = field(default_factory=dict)
    #: Keys merged into the result dict (local or delegated), e.g. provenance.
    annotations: dict[str, Any] = field(default_factory=dict)


class GeoMCPExtension:
    """Base class for GeoMCP node extensions.

    Subclasses set :attr:`name` to a conformance class name. Built-ins use a
    class from :data:`~geonexus.geomcp.conformance.CONFORMANCE_CLASSES`; a
    third-party extension overrides :meth:`conformance_class` to declare its
    own (tier ``extension``, non-``geo.*`` methods, error codes 2900-2999).

    Configuration options listed in :attr:`options` can be set through the
    constructor or :meth:`GeoMCPServer.configure_extension`.
    """

    name: ClassVar[str] = ""
    options: ClassVar[tuple[str, ...]] = ()

    def __init__(self, **options: Any) -> None:
        self.server: GeoMCPServer | None = None
        for option in self.options:
            if not hasattr(self, option):
                setattr(self, option, None)
        self.configure(**options)

    # -- lifecycle ------------------------------------------------------- #
    def conformance_class(self) -> ConformanceClass:
        return CONFORMANCE_CLASSES[self.name]

    def configure(self, **options: Any) -> None:
        unknown = set(options) - set(self.options)
        if unknown:
            raise ExtensionError(f"{self.name}: unknown option(s) {sorted(unknown)}")
        for key, value in options.items():
            setattr(self, key, value)

    def bind(self, server: GeoMCPServer) -> None:
        self.server = server

    def enabled(self) -> bool:
        """Whether this node can serve the class *right now* (manifest flag)."""
        return True

    # -- surface --------------------------------------------------------- #
    def methods(self) -> Mapping[str, Handler]:
        """Extra JSON-RPC methods: name → handler(raw params) → result."""
        return {}

    def capability_details(self) -> dict[str, Any]:
        """Extra facts merged into ``conformance_classes[name]``."""
        return {}

    def legacy_capabilities(self) -> dict[str, Any]:
        """Top-level ``geo.capabilities`` keys kept for pre-1.2 clients."""
        return {}

    def describe(self, params: Any, out: dict[str, Any]) -> None:
        """Contribute to ``geo.describe`` (mutate ``out``)."""

    # -- geo.execute / geo.invoke pipeline -------------------------------- #
    def wrap(self, method: str, params: Any, call: Callable[[Any], dict[str, Any]]) -> Any:
        return call(params)

    def route(self, params: ExecuteParams) -> dict[str, Any] | None:
        return None

    def resolve(self, params: ExecuteParams, state: ExecutionState) -> None:
        return None

    def admit(self, params: ExecuteParams, state: ExecutionState) -> dict[str, Any] | None:
        return None


def load_extension_class(target: str) -> type[GeoMCPExtension]:
    """Import ``"module:Class"`` and check that it is an extension class."""
    module_name, _, attr = target.partition(":")
    module = import_module(module_name)
    cls = getattr(module, attr)
    if not (isinstance(cls, type) and issubclass(cls, GeoMCPExtension)):
        raise ExtensionError(f"{target} is not a GeoMCPExtension subclass")
    return cls


def check_extension(ext: GeoMCPExtension) -> ConformanceClass:
    """Validate an extension instance against its declared conformance class."""
    if not ext.name:
        raise ExtensionError(f"{type(ext).__name__} has no conformance class name")
    cls = ext.conformance_class()
    if cls.name != ext.name:
        raise ExtensionError(f"{type(ext).__name__}: name {ext.name!r} != class {cls.name!r}")
    if ext.name == "core":
        raise ExtensionError("'core' is not an extension")
    if ext.name in CONFORMANCE_CLASSES:
        if cls != CONFORMANCE_CLASSES[ext.name]:
            raise ExtensionError(f"{ext.name!r} is a built-in class and cannot be redefined")
    else:
        try:
            validate_third_party_class(cls)
        except ValueError as exc:
            raise ExtensionError(str(exc)) from exc
    undeclared = set(ext.methods()) - set(cls.methods)
    if undeclared:
        raise ExtensionError(f"{ext.name}: methods not declared by its class: {undeclared}")
    return cls


def discover_extension_entry_points() -> list[Any]:
    """Entry points in :data:`EXTENSION_ENTRY_POINT_GROUP` (not yet loaded)."""
    import importlib.metadata as im

    eps: Any = im.entry_points()
    if hasattr(eps, "select"):
        return list(eps.select(group=EXTENSION_ENTRY_POINT_GROUP))
    return list(eps.get(EXTENSION_ENTRY_POINT_GROUP, []))  # pragma: no cover - py<3.10


def load_extensions(
    server: GeoMCPServer, entry_points: list[Any] | None = None
) -> list[dict[str, Any]]:
    """Attach third-party extensions, each isolated: a broken one is reported,
    never fatal, and never silently dropped (the result lists every outcome)."""
    report: list[dict[str, Any]] = []
    for ep in entry_points if entry_points is not None else discover_extension_entry_points():
        status: dict[str, Any] = {"name": ep.name, "target": getattr(ep, "value", None)}
        try:
            cls = ep.load()
            if not (isinstance(cls, type) and issubclass(cls, GeoMCPExtension)):
                raise ExtensionError("entry point is not a GeoMCPExtension subclass")
            server.add_extension(cls())
            status["status"] = "loaded"
        except Exception as exc:  # noqa: BLE001 - one bad extension must not stop the node
            logger.warning("GeoMCP extension %s failed to load", ep.name, exc_info=True)
            status.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        report.append(status)
    return report
