"""Shared GeoCard Registry — discovery layer of the GeoNexus network.

A registry is a **card-only** service: it stores GeoCards plus the endpoint
of the node that owns each asset. Data itself never moves to the registry
(data stays where it is; only descriptions are shared).


The implementation of the core layers lives in ``geonexus_core``; this package
adds the full SDK's own modules and re-exports both."""

from geonexus_core.registry.client import RegistryClient, RegistryClientError
from geonexus_core.registry.models import (
    REVIEW_STATUSES,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    RegistryEntry,
    RegistrySearchResult,
    SkillDescriptor,
    SkillEntry,
)

from .federation import RegistryFederator
from .server import RegistryServer
from .store import RegistryStore

__all__ = [
    "RegistryClient",
    "RegistryClientError",
    "RegistryEntry",
    "RegistrySearchResult",
    "SkillDescriptor",
    "SkillEntry",
    "RegistryServer",
    "RegistryStore",
    "RegistryFederator",
    "STATUS_PENDING",
    "STATUS_APPROVED",
    "STATUS_REJECTED",
    "REVIEW_STATUSES",
]
