"""Node-local identity. Transport authentication, never request JSON, sets context."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from geonexus_core.geomcp.protocol import GeoMCPProtocolError


AUTH_REQUIRED = 2011


@dataclass(frozen=True)
class InvocationContext:
    subject: str
    tenant: str
    issuer: str = "local"
    key_id: str = "host"
    scopes: frozenset[str] = field(
        default_factory=lambda: frozenset({"geo:execute", "geo:read-results"})
    )
    policy_version: str = "local/1"

    def __post_init__(self):
        for name in ("subject", "tenant", "issuer", "key_id", "policy_version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 256 or "\0" in value:
                raise ValueError("Explicit bounded identity field required: " + name)
        if isinstance(self.scopes, str) or not isinstance(
            self.scopes, (set, frozenset, list, tuple)
        ):
            raise ValueError("Scopes must be an explicit collection")
        if any(not isinstance(s, str) or not s or len(s) > 128 for s in self.scopes):
            raise ValueError("Invalid scope")
        object.__setattr__(self, "scopes", frozenset(self.scopes))

    def require(self, scope):
        if scope not in self.scopes and "*" not in self.scopes:
            raise GeoMCPProtocolError(AUTH_REQUIRED, "Node permission denied", {"scope": scope})

    @property
    def namespace(self):
        return hashlib.sha256((self.issuer + "\0" + self.tenant).encode()).hexdigest()


CURRENT: ContextVar[InvocationContext | None] = ContextVar("geonexus_invocation", default=None)
WORKSPACE: ContextVar[Path | None] = ContextVar("geonexus_workspace", default=None)


@contextmanager
def invocation(context: InvocationContext):
    if not context.subject or not context.tenant:
        raise ValueError("Explicit authenticated subject and local tenant required")
    token = CURRENT.set(context)
    try:
        yield context
    finally:
        CURRENT.reset(token)


def resolve_key(key: str | None, principals: dict[str, Any], legacy_keys=()):
    if key in principals:
        value = principals[key]
        return InvocationContext(**{**value, "scopes": frozenset(value.get("scopes", []))})
    if key and key in legacy_keys:
        identity = "legacy:" + hashlib.sha256(key.encode()).hexdigest()[:24]
        return InvocationContext(subject=identity, tenant=identity, key_id=identity)
    raise GeoMCPProtocolError(AUTH_REQUIRED, "A valid node credential is required")


def safe_child(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise PermissionError("Path escapes the invocation workspace")
    return candidate


def credential(context: InvocationContext, resource: str, reference: str, resolver):
    """Resolver must map (local tenant, resource, opaque credential_ref)."""
    context.require("geo:execute")
    return resolver(context, resource, reference)
