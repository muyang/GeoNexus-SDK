"""Shared GeoCard Registry — discovery layer of the GeoNexus network.

A registry is a **card-only** service: it stores GeoCards plus the endpoint
of the node that owns each asset. Data itself never moves to the registry
(data stays where it is; only descriptions are shared).
"""

from .client import RegistryClient, RegistryClientError
from .models import (
    REVIEW_STATUSES,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    RegistryEntry,
    RegistrySearchResult,
    SkillDescriptor,
    SkillEntry,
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
