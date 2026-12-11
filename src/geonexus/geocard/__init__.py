"""GeoCard — machine-readable identity, capability and contract description
for geospatial assets.

The implementation of the core layers lives in ``geonexus_core``; this package
adds the full SDK's own modules and re-exports both."""

from geonexus_core.geocard.builder import GeoCardBuilder
from geonexus_core.geocard.loader import load_geocard, load_geocard_dict, load_many
from geonexus_core.geocard.model import (
    COMPONENT_ROLES,
    PARAM_SCOPES,
    PARAM_TYPES,
    AccessSection,
    Band,
    Capability,
    ComplianceSection,
    ComponentRef,
    CompositionSection,
    GeoCard,
    GeoCardError,
    GeoCardValidationError,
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
)
from geonexus_core.geocard.validator import (
    ContractResult,
    ContractValidator,
    SchemaReport,
    validate_card_schema,
)

from .visibility import (
    DEFAULT_VISIBILITY,
    GATING_ROLES,
    VISIBILITY_LEVELS,
    VisibilityReport,
    compose_visibility,
    effective_visibility,
    invisible_components,
    normalize_visibility,
)

__all__ = [
    "GeoCard",
    "GeoCardBuilder",
    "GeoCardError",
    "GeoCardValidationError",
    "ContractValidator",
    "ContractResult",
    "SchemaReport",
    "validate_card_schema",
    "load_geocard",
    "load_geocard_dict",
    "load_many",
    "SpatialSection",
    "TemporalSection",
    "Band",
    "IOField",
    "Capability",
    "AccessSection",
    "ProvenanceSection",
    "LicenseField",
    "ComplianceSection",
    "TrustSection",
    "RuntimeSection",
    "RenderingSection",
    "ComponentRef",
    "CompositionSection",
    "ParamSpec",
    "ParamsSection",
    "RecipeRefSection",
    "COMPONENT_ROLES",
    "PARAM_TYPES",
    "PARAM_SCOPES",
    "VISIBILITY_LEVELS",
    "DEFAULT_VISIBILITY",
    "GATING_ROLES",
    "VisibilityReport",
    "normalize_visibility",
    "compose_visibility",
    "effective_visibility",
    "invisible_components",
]
