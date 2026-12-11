"""GeoMCP server.

:class:`GeoMCPServer` provides the GeoMCP capability surface (tools,
resources, GeoCards) on top of the transport-independent
:class:`~geonexus.geomcp.protocol.GeoMCPDispatcher`. A FastAPI HTTP transport
is provided by :meth:`GeoMCPServer.create_app`.
"""

from __future__ import annotations

import functools
import logging
import os
import warnings
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any, Protocol, cast

from geonexus_core.geocard.model import GeoCard
from geonexus_core.geocard.validator import ContractValidator
from geonexus_core.geomcp.models import DescribeParams, ExecuteParams, InvokeParams, PlanParams
from geonexus_core.geomcp.protocol import (
    CONTRACT_NOT_SATISFIED,
    EXECUTION_FAILED,
    GEOCARD_NOT_FOUND,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    SKILL_NOT_FOUND,
    GeoMCPDispatcher,
    GeoMCPProtocolError,
)

from ..geocard.disclosure import disclose
from .conformance import CONFORMANCE_CLASSES, build_manifest
from .extensions import (
    BUILTIN_EXTENSIONS,
    ExecutionState,
    ExtensionError,
    GeoMCPExtension,
    check_extension,
    load_extension_class,
)
from .security import remote_writes_policy, require_secure_bind, write_auth_configured

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "1.0.0"

#: Deprecated constructor keyword → extension option (for warning messages).
_LEGACY_KWARGS: dict[str, dict[str, str]] = {
    "pushdown": {
        "registry_url": "registry_url",
        "forward_timeout": "forward_timeout",
        "forward_api_key": "forward_api_key",
        "defaults": "pushdown_defaults",
    },
    "recipe": {"registry": "recipe_registry"},
    "model": {"backend": "model_backend"},
    "contract-binding": {"registry": "gaag_registry"},
    "operations": {"governance": "governance"},
}


# Internal marker preventing delegation loops (never reaches skill handlers).
DELEGATE_MARKER = "__geonode_delegate"


class ExecutionEngine(Protocol):
    """Interface implemented by anything that can execute a GeoMCP request.

    The Local GeoNode runtime implements this protocol; a custom engine can
    be provided to the server for standalone use.
    """

    def execute(self, params: ExecuteParams) -> dict[str, Any]: ...


class _Tool:
    """A registered GeoMCP tool."""

    def __init__(
        self,
        name: str,
        handler: Any,
        description: str | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.handler = handler
        self.description = description or ""
        self.input_schema = input_schema or {}
        self.output_schema = output_schema or {}

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
        }


def _json_safe(value: Any) -> Any:
    """传输层防御：把 Path / set 这类"能算出来但不能上线"的值转成 JSON 安全形态。

    技能 handler 应该自己返回可序列化的值；但第三方 handler 忘了是常态 ——
    与其让整个节点在 json.dumps 上抛 500（调用方连 JSON-RPC 错误都拿不到），
    不如在这里转换一次，并在文档里写明：输出走线请用字符串路径。
    """
    if isinstance(value, os.PathLike):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(str(v) for v in value)
    return value


class GeoMCPServer:
    """GeoMCP capability server (Core, L0).

    The server implements the frozen core methods and runs the hooks of its
    **extensions** (:mod:`geonexus.geomcp.extensions`); every Profile/Extension
    feature (recipes, model invocation, pushdown, federation, operations,
    contract binding) is an extension. Built-ins are installed by default and
    loaded lazily; third-party ones come from ``extensions=`` or the
    ``geonexus.extensions`` entry-point group.

    Args:
        name: Node / server display name.
        engine: Optional :class:`ExecutionEngine` that runs ``geo.execute``.
        geocard_registry: Optional registry of GeoCards (``get``/``list_cards``).
        skill_registry: Optional registry of skills (``list_skills``).
        contract_validator: Contract checker used to gate ``geo.execute``.
        api_keys: ``X-API-Key`` values accepted for write methods.
        api_key_principals: key → principal (scopes, tenant) for named callers.
        artifact_roots: allowed roots for the HTTP ``/artifact`` endpoint.
        extensions: additional :class:`~geonexus.geomcp.extensions.GeoMCPExtension`
            instances (third-party, or pre-configured built-ins).
        builtin_extensions: ``True`` (default) installs every built-in,
            ``False`` none, or an iterable of built-in names to install.
        allow_insecure: explicitly accept unauthenticated writes from other
            machines (security floor C7 override). Without credentials and
            without this flag, writes are accepted from loopback only and
            :meth:`run` refuses non-loopback hosts.

    Deprecated (1.2, removed in 2.0) — use :meth:`configure_extension`:
        ``registry_url``, ``forward_timeout``, ``forward_api_key``,
        ``pushdown_defaults`` (``pushdown``); ``recipe_registry`` (``recipe``);
        ``model_backend`` (``model``); ``gaag_registry`` (``contract-binding``);
        ``governance`` (``operations``).
    """

    def __init__(
        self,
        name: str = "geonexus-node",
        engine: ExecutionEngine | None = None,
        geocard_registry: Any | None = None,
        skill_registry: Any | None = None,
        contract_validator: ContractValidator | None = None,
        registry_url: str | None = None,
        forward_timeout: float | None = None,
        api_keys: set[str] | None = None,
        forward_api_key: str | None = None,
        model_backend: Any | None = None,
        recipe_registry: Any | None = None,
        artifact_roots: list[str] | None = None,
        gaag_registry: Any | None = None,
        pushdown_defaults: dict[str, Any] | None = None,
        api_key_principals: dict[str, dict[str, Any]] | None = None,
        governance: Any | None = None,
        *,
        extensions: Iterable[GeoMCPExtension] = (),
        builtin_extensions: bool | Iterable[str] = True,
        allow_insecure: bool = False,
    ) -> None:
        self.name = name
        #: Explicit operator override of security floor C7 (see geomcp/security.py):
        #: accept unauthenticated writes from other machines. Off by default.
        self.allow_insecure = allow_insecure
        self.engine = engine
        self.api_keys = set(api_keys or ())
        self.api_key_principals = dict(api_key_principals or {})
        self.api_keys.update(self.api_key_principals)
        # 产物文件服务（GET /artifact）的白名单根（GeoNode 会传自己的 workdir）
        self.artifact_roots = [str(r) for r in (artifact_roots or [])]
        # 插件加载状态（由 GeoNode 经 entry-points 发现后写入），health 面暴露
        self.plugin_status: list[dict[str, Any]] = []
        self.geocard_registry = geocard_registry
        self.skill_registry = skill_registry
        self.contract_validator = contract_validator or ContractValidator()

        self._tools: dict[str, _Tool] = {}
        self._resources: dict[str, dict[str, Any]] = {}
        self._cards: dict[str, GeoCard] = {}

        self._dispatcher = GeoMCPDispatcher(
            capabilities_fn=self._handle_capabilities,
            describe_fn=self._handle_describe,
            execute_fn=self._handle_execute,
            health_fn=self._handle_health,
        )

        # -- extensions --------------------------------------------------- #
        #: name → loaded extension, or the import string of a not-yet-loaded built-in.
        self._extensions: dict[str, GeoMCPExtension | str] = {}
        #: name → load outcome, exposed in ``geo.health`` (never silent).
        self.extension_status: dict[str, dict[str, Any]] = {}
        if builtin_extensions is True:
            wanted = list(BUILTIN_EXTENSIONS)
        elif builtin_extensions is False:
            wanted = []
        else:
            wanted = list(builtin_extensions)
            unknown = set(wanted) - set(BUILTIN_EXTENSIONS)
            if unknown:
                raise ExtensionError(f"unknown built-in extensions: {sorted(unknown)}")
        for ext_name in wanted:
            self._extensions[ext_name] = BUILTIN_EXTENSIONS[ext_name]
            self._register_builtin_methods(ext_name)
        for ext in extensions:
            self.add_extension(ext)

        legacy = {
            "pushdown": {
                "registry_url": registry_url,
                "forward_timeout": forward_timeout,
                "forward_api_key": forward_api_key,
                "defaults": pushdown_defaults,
            },
            "recipe": {"registry": recipe_registry},
            "model": {"backend": model_backend},
            "contract-binding": {"registry": gaag_registry},
            "operations": {"governance": governance},
        }
        for ext_name, options in legacy.items():
            given = {k: v for k, v in options.items() if v is not None}
            if not given:
                continue
            warnings.warn(
                f"GeoMCPServer({', '.join(_LEGACY_KWARGS[ext_name][k] for k in given)}=...) "
                f"is deprecated; use server.configure_extension({ext_name!r}, ...)",
                DeprecationWarning,
                stacklevel=2,
            )
            self.configure_extension(ext_name, **given)

    # ------------------------------------------------------------------ #
    # Extensions
    # ------------------------------------------------------------------ #
    def _register_builtin_methods(self, ext_name: str) -> None:
        for method in CONFORMANCE_CLASSES[ext_name].methods:
            self._dispatcher.register(method, self._method_handler(ext_name, method))

    def _method_handler(self, ext_name: str, method: str) -> Callable[[dict[str, Any]], Any]:
        def handler(params: dict[str, Any]) -> Any:
            ext = self.extension(ext_name)
            if ext is None:
                raise self._unavailable(ext_name)
            return ext.methods()[method](params)

        return handler

    def add_extension(self, ext: GeoMCPExtension) -> GeoMCPExtension:
        """Attach an extension instance (replaces a built-in of the same name)."""
        cls = check_extension(ext)
        existing = self._extensions.get(ext.name)
        if existing is not None and ext.name not in BUILTIN_EXTENSIONS:
            raise ExtensionError(f"extension {ext.name!r} is already installed")
        for method in cls.methods:
            owner = self._method_owner(method)
            if owner not in (None, ext.name):
                raise ExtensionError(f"method {method} is already provided by {owner!r}")
        ext.bind(self)
        self._extensions[ext.name] = ext
        self.extension_status[ext.name] = {"status": "loaded", "class": type(ext).__name__}
        for method, handler in ext.methods().items():
            self._dispatcher.register(method, handler)
        return ext

    def _method_owner(self, method: str) -> str | None:
        for ext_name, ext in self._extensions.items():
            cls = CONFORMANCE_CLASSES[ext_name] if isinstance(ext, str) else ext.conformance_class()
            if method in cls.methods:
                return ext_name
        return None

    def extension(self, name: str) -> GeoMCPExtension | None:
        """The installed extension for a conformance class, loading it on first use.

        Returns ``None`` when it is not installed or cannot be loaded (e.g. its
        optional dependencies are missing); the reason is in
        :attr:`extension_status`.
        """
        ext = self._extensions.get(name)
        if ext is None or isinstance(ext, GeoMCPExtension):
            return ext
        try:
            instance = load_extension_class(ext)()
            check_extension(instance)
        except Exception as exc:  # noqa: BLE001 - missing extras must not break the node
            logger.info("GeoMCP extension %s unavailable: %s", name, exc)
            self._extensions.pop(name)
            self.extension_status[name] = {
                "status": "unavailable",
                "error": f"{type(exc).__name__}: {exc}",
            }
            return None
        instance.bind(self)
        self._extensions[name] = instance
        self.extension_status[name] = {"status": "loaded", "class": type(instance).__name__}
        return instance

    def extensions(self) -> list[GeoMCPExtension]:
        """All installed extensions that could be loaded, in hook order."""
        loaded = [self.extension(name) for name in list(self._extensions)]
        return [ext for ext in loaded if ext is not None]

    def configure_extension(self, name: str, **options: Any) -> GeoMCPExtension:
        """Set options on an installed extension (e.g. ``"recipe", registry=...``)."""
        ext = self.extension(name)
        if ext is None:
            status = self.extension_status.get(name, {}).get("error", "not installed")
            raise ExtensionError(f"extension {name!r} is unavailable: {status}")
        ext.configure(**options)
        return ext

    def _option(self, name: str, option: str, default: Any = None) -> Any:
        ext = self.extension(name)
        return getattr(ext, option, default) if ext is not None else default

    def _set_option(self, name: str, option: str, value: Any) -> None:
        if value is None and self.extension(name) is None:
            return
        self.configure_extension(name, **{option: value})

    def _unavailable(self, name: str) -> GeoMCPProtocolError:
        cls = CONFORMANCE_CLASSES.get(name)
        code, reason = (
            cls.unavailable
            if cls is not None and cls.unavailable
            else (METHOD_NOT_FOUND, "not_installed")
        )
        status = self.extension_status.get(name, {}).get("error", "not installed")
        return GeoMCPProtocolError(
            code,
            f"Conformance class {name!r} is not available on this node ({status})",
            {"reason": reason, "conformance_class": name},
        )

    def _wrap(self, method: str, params: Any, call: Callable[[Any], Any]) -> Any:
        for ext in reversed(self.extensions()):
            call = functools.partial(ext.wrap, method, call=call)
        return call(params)

    # -- deprecated attribute shims (1.2 → removed in 2.0) ---------------- #
    @property
    def registry_url(self) -> str | None:
        return self._option("pushdown", "registry_url")

    @registry_url.setter
    def registry_url(self, value: str | None) -> None:
        self._set_option("pushdown", "registry_url", value)

    @property
    def forward_api_key(self) -> str | None:
        return self._option("pushdown", "forward_api_key")

    @forward_api_key.setter
    def forward_api_key(self, value: str | None) -> None:
        self._set_option("pushdown", "forward_api_key", value)

    @property
    def forward_timeout(self) -> float:
        return self._option("pushdown", "forward_timeout", 60.0)

    @forward_timeout.setter
    def forward_timeout(self, value: float) -> None:
        self._set_option("pushdown", "forward_timeout", value)

    @property
    def pushdown_defaults(self) -> dict[str, Any]:
        return self._option("pushdown", "defaults", {})

    @pushdown_defaults.setter
    def pushdown_defaults(self, value: dict[str, Any] | None) -> None:
        self._set_option("pushdown", "defaults", value)

    @property
    def recipe_registry(self) -> Any | None:
        return self._option("recipe", "registry")

    @recipe_registry.setter
    def recipe_registry(self, value: Any | None) -> None:
        self._set_option("recipe", "registry", value)

    @property
    def model_backend(self) -> Any | None:
        return self._option("model", "backend")

    @model_backend.setter
    def model_backend(self, value: Any | None) -> None:
        self._set_option("model", "backend", value)

    @property
    def gaag_registry(self) -> Any | None:
        return self._option("contract-binding", "registry")

    @gaag_registry.setter
    def gaag_registry(self, value: Any | None) -> None:
        self._set_option("contract-binding", "registry", value)

    @property
    def governance(self) -> Any | None:
        return self._option("operations", "governance")

    @governance.setter
    def governance(self, value: Any | None) -> None:
        self._set_option("operations", "governance", value)

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #
    def register_tool(
        self,
        name: str,
        handler: Any,
        description: str | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> None:
        """Register a tool that can be advertised and executed."""
        self._tools[name] = _Tool(name, handler, description, input_schema, output_schema)
        logger.debug("Registered GeoMCP tool '%s'", name)

    def register_resource(self, name: str, **attributes: Any) -> None:
        """Register a resource (a named, addressable piece of data/service)."""
        self._resources[name] = {"name": name, **attributes}
        logger.debug("Registered GeoMCP resource '%s'", name)

    def register_geocard(self, card: GeoCard) -> None:
        """Register a GeoCard with this server (and its registry when set)."""
        self._cards[card.id] = card
        if self.geocard_registry is not None:
            self.geocard_registry.register(card)
        logger.debug("Registered GeoCard '%s'", card.id)

    # ------------------------------------------------------------------ #
    # Protocol handlers
    # ------------------------------------------------------------------ #
    def _handle_capabilities(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.capabilities()

    def _handle_health(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.health()

    def _handle_describe(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            describe_params = DescribeParams(**params)
        except Exception as exc:
            raise GeoMCPProtocolError(
                INVALID_PARAMS, f"Invalid geo.describe params: {exc}"
            ) from exc
        return self.describe(describe_params)

    def _handle_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            execute_params = ExecuteParams(**params)
        except Exception as exc:
            raise GeoMCPProtocolError(INVALID_PARAMS, f"Invalid geo.execute params: {exc}") from exc
        return self.execute(execute_params)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def capabilities(self) -> dict[str, Any]:
        """Advertise the server's protocol surface."""
        cards = (
            [c.to_dict() for c in self.geocard_registry.list_cards()]
            if self.geocard_registry is not None
            else [c.to_dict() for c in self._cards.values()]
        )
        skills = (
            [s.describe() for s in self.skill_registry.list_skills()]
            if self.skill_registry is not None
            else []
        )
        exts = self.extensions()
        caps: dict[str, Any] = {
            "protocol": "geomcp",
            "version": PROTOCOL_VERSION,
            "node": self.name,
            "methods": self._dispatcher.methods(),
            "tools": [t.describe() for t in self._tools.values()],
            "resources": list(self._resources.keys()),
            "skills": skills,
            # 1.x 兼容：老客户端读的 v2 块保持历史取值（pushdown/federation 恒为 True）
            "v2": {
                "contract_binding": self.gaag_registry is not None,
                "pushdown": True,
                "federation": True,
            },
            "geocards": [c["id"] for c in cards],
            "geocard_ids": [c["id"] for c in cards],
            "operations": {
                "enabled": self.governance is not None,
                "quota_authority": "resource_owner",
                "identity": "node_local",
                "results": "subject_and_tenant_scoped" if self.governance else "legacy",
            },
        }
        for ext in exts:
            caps.update(ext.legacy_capabilities())
        # 1.2 能力清单（docs/LAYERING.md §7）：只声明**此刻真能用**的一致性类。
        caps.update(self.conformance_manifest())
        return caps

    def conformance_manifest(self) -> dict[str, Any]:
        """The ``manifest_version`` / ``conformance`` / ``conformance_classes`` /
        ``security`` keys, built from the installed extensions."""
        exts = self.extensions()
        extra = {e.name: e.conformance_class() for e in exts if e.name not in CONFORMANCE_CLASSES}
        return build_manifest(
            {e.name: e.enabled() for e in exts},
            {e.name: e.capability_details() for e in exts},
            write_auth=write_auth_configured(self),
            remote_writes=remote_writes_policy(self),
            extra_classes=extra,
        )

    # -- delegates kept for API stability --------------------------------- #
    def recipe_planning_capability(self) -> dict[str, Any]:
        ext = self.extension("recipe")
        if ext is None:
            return {"enabled": False, "method": "geo.plan", "reason": "recipe_not_installed"}
        return cast(Any, ext).planning_capability()

    def model_invocation_capability(self) -> dict[str, Any]:
        ext = self.extension("model")
        if ext is None:
            return {"enabled": False, "method": "geo.invoke", "reason": "model_not_installed"}
        return cast(Any, ext).invocation_capability()

    def plan(self, params: PlanParams) -> dict[str, Any]:
        """``geo.plan`` (recipe profile)."""
        ext = self.extension("recipe")
        if ext is None:
            raise self._unavailable("recipe")
        return cast(Any, ext).plan(params)

    def invoke(self, params: InvokeParams) -> dict[str, Any]:
        """``geo.invoke`` (model profile), wrapped by operations governance."""
        ext = self.extension("model")
        if ext is None:
            raise self._unavailable("model")
        return self._wrap("geo.invoke", params, cast(Any, ext).invoke)

    def describe(self, params: DescribeParams | None = None) -> dict[str, Any]:
        """Describe registered GeoCards and/or skills."""
        params = params or DescribeParams()
        if self.geocard_registry is not None:
            cards = self.geocard_registry.list_cards()
        else:
            cards = list(self._cards.values())
        if params.geocards is not None:
            wanted = set(params.geocards)
            cards = [c for c in cards if c.id in wanted]
            missing = sorted(wanted - {c.id for c in cards})
            if missing:
                raise GeoMCPProtocolError(
                    GEOCARD_NOT_FOUND,
                    f"GeoCard(s) not found: {missing}",
                    {"missing": missing},
                )
        if self.skill_registry is not None:
            skills = self.skill_registry.list_skills()
        else:
            skills = []
        if params.skills is not None:
            wanted = set(params.skills)
            skills = [s for s in skills if s.name in wanted]
            missing = sorted(wanted - {s.name for s in skills})
            if missing:
                raise GeoMCPProtocolError(
                    SKILL_NOT_FOUND,
                    f"Skill(s) not found: {missing}",
                    {"missing": missing},
                )
        out: dict[str, Any] = {
            # Disclosure tiers (docs/GEOCARD_ISO19115.md): SYS fields never leave the node.
            "geocards": [disclose(c, params.disclosure or "L3") for c in cards],
            "skills": [s.describe() for s in skills],
            "recipes": [],
        }
        if params.recipes is not None and self.extension("recipe") is None:
            raise self._unavailable("recipe")
        for ext in self.extensions():
            ext.describe(params, out)
        return out

    def execute(self, params: ExecuteParams) -> dict[str, Any]:
        return self._wrap("geo.execute", params, self._execute_unmetered)

    def _execute_unmetered(self, params: ExecuteParams) -> dict[str, Any]:
        """Execute a skill via the engine, gated by contract validation.

        Extension hooks run around the core steps (see
        :mod:`geonexus.geomcp.extensions`): ``route`` may answer before card
        resolution (delegation), ``resolve`` may add cards (federation),
        ``admit`` may answer or reject after the contract gate.
        """
        # 0. A request field owned by a class this node cannot serve is an
        #    explicit error — never silently ignored (C3).
        for ext_name, cls in CONFORMANCE_CLASSES.items():
            if any(getattr(params, f, None) for f in cls.params) and (
                self.extension(ext_name) is None
            ):
                raise self._unavailable(ext_name)
        exts = self.extensions()

        for ext in exts:
            routed = ext.route(params)
            if routed is not None:
                return routed

        # 1. Resolve the GeoCards referenced by the request.
        resolved_cards: list[GeoCard] = []
        for card_id in params.geocards or []:
            card = self._resolve_card(card_id)
            if card is None:
                raise GeoMCPProtocolError(
                    GEOCARD_NOT_FOUND,
                    f"GeoCard not found: {card_id}",
                    {"missing": card_id},
                )
            resolved_cards.append(card)
        state = ExecutionState(cards=resolved_cards)
        for ext in exts:
            ext.resolve(params, state)

        # 2. Contract satisfaction gating (C4) — every card, local or federated.
        spatial = params.spatial
        temporal = params.temporal
        for card in state.cards:
            contract_result = self.contract_validator.check(
                card,
                bbox=spatial.bbox if spatial else None,
                crs=spatial.crs if spatial else None,
                start=temporal.start if temporal else None,
                end=temporal.end if temporal else None,
            )
            if not contract_result.satisfied:
                raise GeoMCPProtocolError(
                    CONTRACT_NOT_SATISFIED,
                    f"GeoCard '{card.id}' does not satisfy the request contract",
                    {
                        "geocard": card.id,
                        "reasons": contract_result.reasons,
                        "warnings": contract_result.warnings,
                    },
                )

        result: Any = None
        for ext in exts:
            result = ext.admit(params, state)
            if result is not None:
                break

        # 3. Execute via the engine (Local GeoNode runtime) or a registered tool.
        #    The delegation marker is internal and must not reach handlers.
        if result is None:
            clean_params = params.model_copy(deep=True)
            clean_params.params.pop(DELEGATE_MARKER, None)
            if self.engine is not None:
                result = self.engine.execute(clean_params)
            else:
                tool = self._tools.get(clean_params.skill)
                if tool is None:
                    raise GeoMCPProtocolError(
                        SKILL_NOT_FOUND,
                        f"Skill not found: {clean_params.skill}",
                        {"available": list(self._tools.keys())},
                    )
                result = self._run_tool(tool, clean_params)
        if isinstance(result, dict):
            result.update(state.annotations)
        return result

    def health(self) -> dict[str, Any]:
        """Health check payload."""
        return {
            "status": "ok",
            "node": self.name,
            "protocol": "geomcp",
            "version": PROTOCOL_VERSION,
            "time": datetime.now(timezone.utc).isoformat(),
            "plugins": self.plugin_status,
            "extensions": dict(self.extension_status),
        }

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #
    def set_registry(self, registry_url: str | None) -> None:
        """Bind (or unbind) this server to a shared GeoCard Registry.

        When bound, requests referencing unknown GeoCards are delegated to
        their owning node (``pushdown`` extension).
        """
        self.registry_url = registry_url
        logger.info("GeoMCP server '%s' registry binding: %s", self.name, registry_url)

    def _resolve_card(self, card_id: str) -> GeoCard | None:
        if self.geocard_registry is not None:
            return self.geocard_registry.get(card_id)
        return self._cards.get(card_id)

    def _run_tool(self, tool: _Tool, params: ExecuteParams) -> dict[str, Any]:
        try:
            result = tool.handler(params.params)
        except GeoMCPProtocolError:
            raise
        except Exception as exc:  # noqa: BLE001 - tool boundary
            logger.exception("Tool '%s' failed", tool.name)
            raise GeoMCPProtocolError(
                EXECUTION_FAILED,
                f"Tool '{tool.name}' failed: {exc}",
            ) from exc
        if not isinstance(result, dict):
            raise GeoMCPProtocolError(
                EXECUTION_FAILED,
                f"Tool '{tool.name}' must return a dict, got {type(result).__name__}",
            )
        return {
            "status": "ok",
            "skill": params.skill,
            "outputs": result,
            "geocards": params.geocards,
            "executed_by": "tool",
            "request_id": params.request_id,
        }

    # ------------------------------------------------------------------ #
    # HTTP transport
    # ------------------------------------------------------------------ #
    def create_app(self) -> Any:
        """Create a FastAPI application exposing the GeoMCP HTTP transport.

        Thin delegate to :func:`geonexus.geomcp.http.create_app`, which needs
        the ``server`` extra. Kept here for API stability.
        """
        try:
            from .http import create_app
        except ImportError as exc:  # pragma: no cover - depends on installed extras
            raise ImportError(
                "The GeoMCP HTTP transport needs FastAPI: pip install 'geonexus-sdk[server]'"
            ) from exc
        return create_app(self)

    def run(
        self,
        host: str = "127.0.0.1",
        port: int = 8787,
        log_level: str = "info",
        *,
        allow_insecure: bool = False,
    ) -> None:
        """Run the FastAPI transport with uvicorn (blocking).

        Raises :class:`~geonexus.geomcp.security.InsecureBindError` for a
        non-loopback ``host`` when no write authentication is configured,
        unless ``allow_insecure`` is given (security floor C7).
        """
        require_secure_bind(self, host, allow_insecure=allow_insecure)
        import uvicorn

        uvicorn.run(self.create_app(), host=host, port=port, log_level=log_level)
