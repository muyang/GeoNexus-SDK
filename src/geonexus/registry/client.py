"""Compatibility shim — the implementation lives in ``geonexus_core.registry.client``.

Existing imports (``from geonexus.registry.client import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.registry.client import (  # noqa: F401
    TYPE_CHECKING,
    Any,
    GeoCard,
    RegistryClient,
    RegistryClientError,
    _httpx,
    annotations,
    logger,
    logging,
)

__all__ = [
    "Any",
    "GeoCard",
    "RegistryClient",
    "RegistryClientError",
    "TYPE_CHECKING",
    "_httpx",
    "annotations",
    "logger",
    "logging",
]
