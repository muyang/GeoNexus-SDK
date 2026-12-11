"""Compatibility shim — the implementation lives in ``geonexus_core.geomcp.client``.

Existing imports (``from geonexus.geomcp.client import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geomcp.client import (  # noqa: F401
    TYPE_CHECKING,
    Any,
    GeoMCPClient,
    GeoMCPClientError,
    SpatialContext,
    TemporalContext,
    _httpx,
    annotations,
    build_request,
    logger,
    logging,
    make_request_id,
)

__all__ = [
    "Any",
    "GeoMCPClient",
    "GeoMCPClientError",
    "SpatialContext",
    "TYPE_CHECKING",
    "TemporalContext",
    "_httpx",
    "annotations",
    "build_request",
    "logger",
    "logging",
    "make_request_id",
]
