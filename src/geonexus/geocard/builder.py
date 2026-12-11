"""Compatibility shim — the implementation lives in ``geonexus_core.geocard.builder``.

Existing imports (``from geonexus.geocard.builder import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geocard.builder import (  # noqa: F401
    AccessSection,
    Any,
    Band,
    Capability,
    ComplianceSection,
    ComponentRef,
    CompositionSection,
    GeoCard,
    GeoCardBuilder,
    InterfaceSection,
    IOField,
    LicenseField,
    ParamSpec,
    ParamsSection,
    ProvenanceSection,
    RecipeRefSection,
    RenderingSection,
    RuntimeSection,
    SpatialSection,
    TemporalSection,
    TrustSection,
    annotations,
)

__all__ = [
    "AccessSection",
    "Any",
    "Band",
    "Capability",
    "ComplianceSection",
    "ComponentRef",
    "CompositionSection",
    "GeoCard",
    "GeoCardBuilder",
    "IOField",
    "InterfaceSection",
    "LicenseField",
    "ParamSpec",
    "ParamsSection",
    "ProvenanceSection",
    "RecipeRefSection",
    "RenderingSection",
    "RuntimeSection",
    "SpatialSection",
    "TemporalSection",
    "TrustSection",
    "annotations",
]
