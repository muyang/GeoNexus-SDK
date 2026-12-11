"""Compatibility shim — the implementation lives in ``geonexus_core.registry.models``.

Existing imports (``from geonexus.registry.models import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.registry.models import (  # noqa: F401
    REVIEW_STATUSES,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
    Any,
    BaseModel,
    ContractResult,
    Field,
    GeoCard,
    PluginEntry,
    RegistryEntry,
    RegistrySearchResult,
    SkillDescriptor,
    SkillEntry,
    annotations,
    datetime,
    timezone,
)

__all__ = [
    "Any",
    "BaseModel",
    "ContractResult",
    "Field",
    "GeoCard",
    "PluginEntry",
    "REVIEW_STATUSES",
    "RegistryEntry",
    "RegistrySearchResult",
    "STATUS_APPROVED",
    "STATUS_PENDING",
    "STATUS_REJECTED",
    "SkillDescriptor",
    "SkillEntry",
    "annotations",
    "datetime",
    "timezone",
]
