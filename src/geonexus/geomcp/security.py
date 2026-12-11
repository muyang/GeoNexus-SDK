"""Security floor C7 (docs/LAYERING.md): no unauthenticated writes off-loopback.

A GeoMCP node that is reachable beyond the local machine MUST authenticate
state-changing calls (``geo.execute``, ``geo.invoke``, any non-``geo.*``
extension method) and file egress (``/artifact``). Two layers enforce it:

1. **Bind time** — :func:`require_secure_bind` refuses to listen on a
   non-loopback address unless credentials are configured, or the operator
   passed an explicit ``allow_insecure`` override (CLI ``--insecure``).
2. **Request time** — :func:`remote_write_allowed` rejects writes from
   non-loopback clients when no credentials exist, however the app is served.

Discovery (``geo.capabilities``/``geo.describe``/``geo.health``) stays open.
This module is part of the Core: standard library only.
"""

from __future__ import annotations

import ipaddress
import logging
from typing import TYPE_CHECKING, Any

from geonexus_core.geomcp.protocol import WRITE_METHODS


if TYPE_CHECKING:
    from .server import GeoMCPServer

logger = logging.getLogger(__name__)

#: Read-only GeoNexus methods; everything else is treated as a write.
READ_METHODS = frozenset({"geo.capabilities", "geo.describe", "geo.health", "geo.plan"})

REMOTE_WRITES_AUTHENTICATED = "authenticated"
REMOTE_WRITES_LOOPBACK_ONLY = "loopback_only"
REMOTE_WRITES_INSECURE = "open_insecure"


class InsecureBindError(RuntimeError):
    """Refused to listen beyond loopback without write authentication."""


def is_loopback(host: str | None) -> bool:
    """Whether ``host`` only reaches this machine (``0.0.0.0``/``::`` do not)."""
    if not host:
        return False
    name = host.strip().strip("[]").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False  # a hostname may resolve anywhere: treat as remote


def is_write_method(method: str | None) -> bool:
    """Fail safe: unknown and extension methods count as writes."""
    if not isinstance(method, str):
        return False
    return method in WRITE_METHODS or method not in READ_METHODS


def write_auth_configured(server: GeoMCPServer) -> bool:
    return bool(server.api_keys or server.api_key_principals or server.governance)


def remote_writes_policy(server: GeoMCPServer) -> str:
    """How writes from other machines are treated (advertised in the manifest)."""
    if write_auth_configured(server):
        return REMOTE_WRITES_AUTHENTICATED
    if server.allow_insecure:
        return REMOTE_WRITES_INSECURE
    return REMOTE_WRITES_LOOPBACK_ONLY


def require_secure_bind(server: GeoMCPServer, host: str, *, allow_insecure: bool = False) -> None:
    """Refuse a non-loopback bind without credentials (C7).

    ``allow_insecure`` (or ``server.allow_insecure``) is the operator's explicit,
    logged override, for a trusted network or a node behind an authenticating
    proxy. The node then advertises ``remote_writes: open_insecure``.
    """
    if is_loopback(host) or write_auth_configured(server):
        return
    if allow_insecure or server.allow_insecure:
        server.allow_insecure = True
        logger.warning(
            "SECURITY: GeoMCP node '%s' listens on %s WITHOUT write authentication "
            "(explicit insecure override). Anyone who can reach it can execute.",
            server.name,
            host,
        )
        return
    raise InsecureBindError(
        f"Refusing to listen on {host!r}: GeoMCP node '{server.name}' has no write "
        "authentication. Configure API keys (--api-key / api_keys=...) or node "
        "governance, bind to 127.0.0.1, or pass --insecure / allow_insecure=True "
        "to override explicitly (docs/LAYERING.md, C7)."
    )


def is_local_client(host: str | None) -> bool:
    """Whether an ASGI client address is on this machine.

    Network peers always arrive as IP addresses. No address (Unix socket) or a
    non-IP placeholder (in-process transports such as Starlette's TestClient)
    means the caller is local by construction.
    """
    if host is None:
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return True


def remote_write_allowed(server: GeoMCPServer, client_host: str | None) -> bool:
    """Request-time check for a write when *no* credentials are configured."""
    return server.allow_insecure or is_local_client(client_host)


def client_host(scope_or_request: Any) -> str | None:
    """Client IP from an ASGI scope dict or a Starlette request."""
    client = (
        scope_or_request.get("client")
        if isinstance(scope_or_request, dict)
        else getattr(scope_or_request, "client", None)
    )
    if not client:
        return None
    host = client[0] if isinstance(client, (tuple, list)) else getattr(client, "host", None)
    return str(host) if host is not None else None
