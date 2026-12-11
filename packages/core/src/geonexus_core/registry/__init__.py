"""Shared GeoCard Registry — discovery layer of the GeoNexus network.

A registry is a **card-only** service: it stores GeoCards plus the endpoint
of the node that owns each asset. Data itself never moves to the registry
(data stays where it is; only descriptions are shared).
"""

from .client import RegistryClient, RegistryClientError
from .models import (
    RegistryEntry,
    RegistrySearchResult,
    SkillDescriptor,
    SkillEntry,
)
from .vocab import (
    REVIEW_STATUSES,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)

__all__ = [
    "RegistryClient",
    "RegistryClientError",
    "RegistryEntry",
    "RegistrySearchResult",
    "SkillDescriptor",
    "SkillEntry",
    "STATUS_PENDING",
    "STATUS_APPROVED",
    "STATUS_REJECTED",
    "REVIEW_STATUSES",
]
