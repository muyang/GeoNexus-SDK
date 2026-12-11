"""GeoMCP conformance classes: the capability manifest (see docs/LAYERING.md).

One table, :data:`CONFORMANCE_CLASSES`, says for every tier-classified feature
which methods and error codes it owns, how stable it is, and whether it is
Core (L0), a Profile (L1) or an Extension (L2). The server builds the
``conformance`` / ``conformance_classes`` keys of ``geo.capabilities`` from it.
Clients use :func:`conforms_to`, which also understands nodes that predate the
manifest by reading their legacy capability keys.

The module is part of the Core: standard library only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from geonexus_core.geomcp.protocol import (
    AUTHORIZATION_REQUIRED,
    CONTRACT_BINDING_REJECTED,
    CONTRACT_NOT_SATISFIED,
    EXECUTION_FAILED,
    FEDERATION_UNRESOLVED,
    GEOCARD_NOT_FOUND,
    IDEMPOTENCY_CONFLICT,
    INVALID_ARGUMENT,
    INVOCATION_PENDING,
    PUSHDOWN_UNRESOLVED,
    QUOTA_EXCEEDED,
    RECIPE_NOT_FOUND,
    RECIPE_PARAM_INVALID,
    SKILL_NOT_FOUND,
)

#: Version of the manifest format itself (the shape of ``conformance_classes``).
MANIFEST_VERSION = "1.0"

TIER_CORE = "core"
TIER_PROFILE = "profile"
TIER_EXTENSION = "extension"
TIERS = (TIER_CORE, TIER_PROFILE, TIER_EXTENSION)

STABILITY_STABLE = "stable"
STABILITY_PROVISIONAL = "provisional"
STABILITY_EXPERIMENTAL = "experimental"

#: Error-code allocation. Codes 2000–2013 predate the tiers and keep their
#: values; their owner is recorded per class below. New codes are allocated in
#: blocks of 100 per conformance class, starting at 2100. 2900–2999 is
#: reserved for vendor / private extensions and is never allocated here.
CORE_ERROR_CODE_RANGE = range(2000, 2100)
VENDOR_ERROR_CODE_RANGE = range(2900, 3000)


@dataclass(frozen=True)
class ConformanceClass:
    """One independently claimable feature set of a GeoMCP node."""

    name: str
    version: str
    tier: str
    stability: str
    description: str
    methods: tuple[str, ...] = ()
    error_codes: tuple[int, ...] = ()
    #: Request fields this class adds to existing methods (e.g. ``geo.execute``).
    params: tuple[str, ...] = ()
    #: ``(error_code, reason)`` a node returns when a request uses this class
    #: but no extension for it is installed (or it failed to load). ``None``
    #: means "fall through to JSON-RPC METHOD_NOT_FOUND".
    unavailable: tuple[int, str] | None = None

    @property
    def id(self) -> str:
        """``name/version``, the token listed in ``capabilities["conformance"]``."""
        return f"{self.name}/{self.version}"

    def describe(self, enabled: bool, **detail: Any) -> dict[str, Any]:
        out: dict[str, Any] = {
            "version": self.version,
            "tier": self.tier,
            "stability": self.stability,
            "enabled": enabled,
            "methods": list(self.methods),
            "params": list(self.params),
            "error_codes": list(self.error_codes),
        }
        if detail:
            out.update(detail)
        return out


CONFORMANCE_CLASSES: dict[str, ConformanceClass] = {
    c.name: c
    for c in (
        ConformanceClass(
            "core",
            "1.0",
            TIER_CORE,
            STABILITY_STABLE,
            "JSON-RPC envelope, frozen discovery/execution methods, contract gate.",
            methods=("geo.capabilities", "geo.describe", "geo.execute", "geo.health"),
            error_codes=(
                CONTRACT_NOT_SATISFIED,
                SKILL_NOT_FOUND,
                GEOCARD_NOT_FOUND,
                EXECUTION_FAILED,
                INVALID_ARGUMENT,
            ),
        ),
        ConformanceClass(
            "recipe",
            "1.0",
            TIER_PROFILE,
            STABILITY_STABLE,
            "geo.plan: materialize a recipe plus parameters into a run plan.",
            methods=("geo.plan",),
            error_codes=(RECIPE_NOT_FOUND, RECIPE_PARAM_INVALID),
            unavailable=(RECIPE_NOT_FOUND, "recipe_registry_not_configured"),
        ),
        ConformanceClass(
            "model",
            "1.0",
            TIER_PROFILE,
            STABILITY_PROVISIONAL,
            "geo.invoke: call a type=model GeoCard through an inference provider.",
            methods=("geo.invoke",),
            unavailable=(INVALID_ARGUMENT, "model_backend_not_configured"),
        ),
        ConformanceClass(
            "pushdown",
            "1.0",
            TIER_PROFILE,
            STABILITY_PROVISIONAL,
            "Delegate geo.execute to the node that owns the data, via a registry.",
            error_codes=(PUSHDOWN_UNRESOLVED,),
            params=("pushdown_spec",),
            unavailable=(PUSHDOWN_UNRESOLVED, "pushdown_not_available"),
        ),
        ConformanceClass(
            "federation",
            "1.0",
            TIER_PROFILE,
            STABILITY_PROVISIONAL,
            "Resolve federated_sources (<registry_url>#<card_id>) one hop across registries.",
            error_codes=(FEDERATION_UNRESOLVED,),
            params=("federated_sources",),
            unavailable=(FEDERATION_UNRESOLVED, "federation_not_available"),
        ),
        ConformanceClass(
            "operations",
            "1.0",
            TIER_PROFILE,
            STABILITY_PROVISIONAL,
            "Owner-local identity, tenant scoping, quota and idempotent settlement.",
            error_codes=(
                QUOTA_EXCEEDED,
                AUTHORIZATION_REQUIRED,
                IDEMPOTENCY_CONFLICT,
                INVOCATION_PENDING,
            ),
        ),
        ConformanceClass(
            "contract-binding",
            "1.0",
            TIER_EXTENSION,
            STABILITY_EXPERIMENTAL,
            "GAAG contract_binding: execution must be authorized by a registered contract.",
            error_codes=(CONTRACT_BINDING_REJECTED,),
            params=("contract_binding",),
            unavailable=(CONTRACT_BINDING_REJECTED, "no_gaag_registry"),
        ),
    )
}


def validate_third_party_class(cls: ConformanceClass) -> None:
    """Rules for conformance classes contributed by third-party extensions.

    Third parties may add **Extensions (L2)** only: they cannot redefine a
    built-in class, claim Core/Profile tier, take ``geo.*`` method names
    (reserved for GeoNexus) or use error codes outside the vendor block.
    """
    if cls.name in CONFORMANCE_CLASSES:
        raise ValueError(f"conformance class {cls.name!r} is built in")
    if cls.tier != TIER_EXTENSION:
        raise ValueError(f"third-party class {cls.name!r} must have tier 'extension'")
    reserved = [m for m in cls.methods if m.startswith("geo.")]
    if reserved:
        raise ValueError(f"'geo.*' method names are reserved for GeoNexus: {reserved}")
    stray = [c for c in cls.error_codes if c not in VENDOR_ERROR_CODE_RANGE]
    if stray:
        raise ValueError(f"third-party error codes must be in 2900-2999: {stray}")


def error_code_owner(code: int) -> str | None:
    """Name of the conformance class that owns a GeoNexus error code."""
    for cls in CONFORMANCE_CLASSES.values():
        if code in cls.error_codes:
            return cls.name
    return None


def build_manifest(
    enabled: Mapping[str, bool],
    details: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    write_auth: bool,
    remote_writes: str | None = None,
    extra_classes: Mapping[str, ConformanceClass] | None = None,
) -> dict[str, Any]:
    """The additive ``geo.capabilities`` keys for a node.

    Args:
        enabled: class name → whether this node can serve it right now. Core is
            always enabled. Unknown names are rejected so that a typo can't
            advertise a feature.
        details: optional class name → extra facts merged into that class entry.
        write_auth: whether state-changing methods require an authenticated
            caller (security floor C7).
        remote_writes: how writes from other machines are treated:
            ``authenticated``, ``loopback_only`` or ``open_insecure``
            (defaults from ``write_auth``).
        extra_classes: third-party classes contributed by installed extensions.
    """
    classes = {**CONFORMANCE_CLASSES, **dict(extra_classes or {})}
    unknown = set(enabled) - set(classes)
    if unknown:
        raise ValueError(f"unknown conformance classes: {sorted(unknown)}")
    details = details or {}
    flags = {name: bool(enabled.get(name, False)) for name in classes}
    flags["core"] = True
    return {
        "manifest_version": MANIFEST_VERSION,
        "conformance": [classes[n].id for n, on in flags.items() if on],
        "conformance_classes": {
            name: cls.describe(flags[name], **dict(details.get(name, {})))
            for name, cls in classes.items()
        },
        "security": {
            "write_auth": "required" if write_auth else "none",
            "remote_writes": remote_writes or ("authenticated" if write_auth else "loopback_only"),
        },
    }


def _legacy_flags(capabilities: Mapping[str, Any]) -> dict[str, bool]:
    """Infer class availability from pre-manifest capability keys (≤ 1.1.x)."""

    def flag(key: str) -> bool:
        section = capabilities.get(key)
        return bool(isinstance(section, Mapping) and section.get("enabled"))

    raw_v2 = capabilities.get("v2")
    v2: Mapping[str, Any] = raw_v2 if isinstance(raw_v2, Mapping) else {}
    return {
        "core": capabilities.get("protocol") == "geomcp",
        "recipe": flag("recipe_planning"),
        "model": flag("model_invocation"),
        "operations": flag("operations"),
        # Legacy nodes reported these unconditionally; they are unverifiable,
        # so a careful client should treat them as best-effort.
        "pushdown": bool(v2.get("pushdown")),
        "federation": bool(v2.get("federation")),
        "contract-binding": bool(v2.get("contract_binding")),
    }


def _parse(token: str) -> tuple[str, int, int]:
    name, _, version = token.partition("/")
    major, _, minor = (version or "0").partition(".")
    return name, int(major), int(minor or 0)


def conforms_to(capabilities: Mapping[str, Any], requirement: str) -> bool:
    """Whether a node's ``geo.capabilities`` result satisfies ``requirement``.

    ``requirement`` is ``"name"`` or ``"name/MAJOR.MINOR"``. A claim satisfies
    a requirement when the name and MAJOR match and the claimed MINOR is at
    least the required one. Nodes without a manifest are judged from their
    legacy keys, which only ever imply version ``1.0``.
    """
    name, major, minor = _parse(requirement if "/" in requirement else f"{requirement}/0.0")
    claims = capabilities.get("conformance")
    if not isinstance(claims, list):
        if not _legacy_flags(capabilities).get(name, False):
            return False
        claims = [f"{name}/1.0"]
    for claim in claims:
        if not isinstance(claim, str):
            continue
        try:
            c_name, c_major, c_minor = _parse(claim)
        except ValueError:
            continue
        if c_name == name and (major == 0 or (c_major == major and c_minor >= minor)):
            return True
    return False
