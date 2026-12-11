"""GeoCard data model.

GeoCard is the machine-readable identity, capability and contract description
for a geospatial asset. This module defines the typed Pydantic model of a
GeoCard together with its sections.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

logger = logging.getLogger(__name__)


def _strip_none_values(value: Any) -> Any:
    """Recursively remove None values from dicts and lists (for serialization)."""
    if isinstance(value, dict):
        return {k: _strip_none_values(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_strip_none_values(v) for v in value if v is not None]
    return value


class GeoCardError(Exception):
    """Base error for the GeoCard SDK."""


class GeoCardValidationError(GeoCardError):
    """Raised when a GeoCard does not satisfy the official JSON schema."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("GeoCard validation failed:\n- " + "\n- ".join(errors))


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #
class Semantics(BaseModel):
    """Variable Semantics: what a band, field, input or output means."""

    model_config = ConfigDict(extra="forbid")

    concept: str | None = Field(default=None, description="URI of the observed property.")
    standard_name: str | None = Field(default=None, description="e.g. a CF standard name.")
    unit: str | None = Field(default=None, description="UCUM unit, e.g. 'm', 'K'.")
    crs: str | None = None


class Party(BaseModel):
    """CI_Responsibility: a party and its CI_RoleCode role."""

    model_config = ConfigDict(extra="forbid")

    role: str | None = Field(default=None, description="CI_RoleCode, e.g. 'pointOfContact'.")
    name: str | None = None
    organisation: str | None = None
    email: str | None = None
    url: str | None = None
    phone: str | None = None
    address: str | None = None


class Locale(BaseModel):
    """PT_Locale: Language Code, Country Code, Character Set Encoding."""

    model_config = ConfigDict(extra="forbid")

    language: str = Field(description="ISO 639-2/T (e.g. 'eng', 'zho') or ISO 639-1 code.")
    country: str | None = Field(default=None, description="ISO 3166-1 code, e.g. 'CN'.")
    encoding: str | None = Field(default=None, description="MD_CharacterSetCode, e.g. 'utf8'.")


class OnlineResource(BaseModel):
    """CI_OnlineResource."""

    model_config = ConfigDict(extra="forbid")

    url: str
    protocol: str | None = None
    name: str | None = None
    description: str | None = None
    function: str | None = Field(default=None, description="CI_OnLineFunctionCode.")


class Identifier(BaseModel):
    """MD_Identifier (Citation ID), e.g. a DOI."""

    model_config = ConfigDict(extra="forbid")

    code: str
    codespace: str | None = None


class CitationDate(BaseModel):
    """CI_Date."""

    model_config = ConfigDict(extra="forbid")

    type: str = Field(description="CI_DateTypeCode, e.g. 'creation', 'revision'.")
    date: str


class VerticalExtent(BaseModel):
    """EX_VerticalExtent."""

    model_config = ConfigDict(extra="forbid")

    min: float | None = None
    max: float | None = None
    unit: str | None = None
    crs: str | None = None


class SpatialSection(BaseModel):
    """Spatial extent and geometry characteristics."""

    model_config = ConfigDict(extra="forbid")

    bbox: list[float] | None = Field(
        default=None,
        description="Bounding box [west, south, east, north] (or 6 values for 3D).",
    )
    crs: str | None = Field(default=None, description="e.g. 'EPSG:4326'.")
    resolution: float | None = Field(default=None, ge=0, description="Best resolution in metres.")
    geometry: str | None = Field(default=None, description="Optional GeoJSON geometry string.")
    vertical: VerticalExtent | None = None


class TemporalSection(BaseModel):
    """Temporal coverage of the asset."""

    model_config = ConfigDict(extra="forbid")

    start: str | None = Field(default=None, description="ISO 8601 start.")
    end: str | None = Field(default=None, description="ISO 8601 end.")
    interval: str | None = Field(default=None, description="e.g. 'P16D'.")


class Band(BaseModel):
    """A spectral or thematic band."""

    model_config = ConfigDict(extra="forbid")

    name: str
    dtype: str | None = Field(default=None, description="e.g. 'uint16'.")
    units: str | None = Field(default=None, description="e.g. 'dn', 'reflectance'.")
    description: str | None = None
    min: float | None = None
    max: float | None = None
    nodata: float | None = None
    scale: float | None = Field(default=None, description="MD_SampleDimension.scaleFactor.")
    offset: float | None = None
    wavelength: dict[str, Any] | None = Field(
        default=None, description="MI_Band peak response: {center, width, unit}."
    )
    semantics: Semantics | None = None


class IOField(BaseModel):
    """An input or output declaration of a skill / model / workflow."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: str = Field(description="e.g. 'raster', 'vector', 'number', 'string'.")
    description: str | None = None
    required: bool = False
    semantics: Semantics | None = None
    format: str | None = Field(default=None, description="Media type, e.g. 'image/tiff'.")

    @field_serializer("required")
    def _serialize_required(self, value: bool) -> bool | None:
        """Omit ``required`` when False.

        The official GeoCard schema allows ``required`` on ``inputs`` items
        but not on ``outputs`` items; omitting the default keeps emitted
        cards schema-valid for both.
        """
        return value if value else None


class Capability(BaseModel):
    """A named capability provided by the asset."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None


class AccessSection(BaseModel):
    """How to reach the asset."""

    model_config = ConfigDict(extra="forbid")

    protocol: str | None = Field(default=None, description="e.g. 'geomcp', 'https'.")
    endpoint: str | None = Field(default=None, description="URL or endpoint id.")
    auth: str | None = Field(default=None, description="e.g. 'none', 'apikey'.")
    format: str | None = Field(default=None, description="e.g. 'GeoTIFF', 'COG'.")


class ProvenanceSection(BaseModel):
    """Where the asset came from."""

    model_config = ConfigDict(extra="forbid")

    provider: str | None = None
    source: str | None = None
    lineage: str | None = None


class LicenseField(BaseModel):
    """Structured license description."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    url: str | None = None


class ComplianceSection(BaseModel):
    """Sovereignty and compliance constraints."""

    model_config = ConfigDict(extra="forbid")

    sovereignty: str | None = Field(
        default=None, description="Governing jurisdiction, e.g. 'BR', 'local-node'."
    )
    restrictions: list[str] = Field(default_factory=list)
    sensitivity: str | None = Field(
        default=None,
        description="One of public, restricted, sensitive, secret.",
    )


class TrustSection(BaseModel):
    """Trust metadata. MVP: informational, not scientifically validated."""

    model_config = ConfigDict(extra="forbid")

    verified: bool = False
    score: float | None = Field(default=None, ge=0, le=1)


class RuntimeSection(BaseModel):
    """Runtime requirements for compute assets."""

    model_config = ConfigDict(extra="forbid")

    cpu: Any | None = Field(default=None, description="Cores (int) or '2'.")
    memory: str | None = Field(default=None, description="e.g. '4Gi'.")
    gpu: str | None = Field(default=None, description="e.g. 'none'.")


class InterfaceSection(BaseModel):
    """Interface versioning information."""

    model_config = ConfigDict(extra="forbid")

    type: str | None = Field(default=None, description="e.g. 'geomcp-skill'.")
    version: str | None = Field(default=None, description="e.g. '1.0'.")


class RenderingSection(BaseModel):
    """Visualisation hints."""

    model_config = ConfigDict(extra="forbid")

    min: float | None = None
    max: float | None = None
    colormap: str | None = None
    opacity: float | None = Field(default=None, ge=0, le=1)


#: Roles a component may take inside a composite asset. Deliberately the same
#: vocabulary as ``GeoCard.type`` so a case never invents a second one — a
#: report is a ``knowledge`` component whose own card declares
#: ``interface.type: report``.
COMPONENT_ROLES = (
    "data",
    "model",
    "skill",
    "agent",
    "workflow",
    "knowledge",
    "compute",
)

#: Parameter kinds understood by :class:`ParamSpec`.
PARAM_TYPES = (
    "string",
    "number",
    "integer",
    "boolean",
    "time",
    "bbox",
    "geometry",
    "enum",
    "ref",
)

#: ``scope`` values for :class:`ParamSpec`.
PARAM_SCOPES = ("reusable", "fixed")


class ComponentRef(BaseModel):
    """One component of a composite asset (``type: workflow``).

    A reference — never a copy. The referenced card keeps its own identity,
    access, licence and compliance, so reusing a case does not move data.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="GeoCard id of the referenced asset.")
    role: str = Field(
        default="data",
        description="One of: " + ", ".join(COMPONENT_ROLES) + ".",
    )
    step: str | None = Field(
        default=None,
        description="Step id in the recipe that consumes or produces this component.",
    )
    required: bool = Field(
        default=True,
        description="False when the composite still runs without this component.",
    )
    alias: str | None = Field(
        default=None,
        description="Local name used by the recipe, when it differs from the card id.",
    )


class CompositionSection(BaseModel):
    """What a composite asset is made of.

    Answers "which assets, in which role" without embedding any of them, so a
    reader can see the shape of a solution and a validator can check that every
    reference resolves.
    """

    model_config = ConfigDict(extra="forbid")

    components: list[ComponentRef] = Field(default_factory=list)
    template: str | None = Field(
        default=None,
        description="Optional document/report template id bound to this composition.",
    )

    @field_validator("components")
    @classmethod
    def _unique_components(cls, value: list[ComponentRef]) -> list[ComponentRef]:
        """Reject duplicate ``(id, role)`` pairs and empty ids."""
        seen: set[tuple[str, str]] = set()
        for item in value:
            if not item.id or not item.id.strip():
                raise ValueError("composition.components[].id must not be empty")
            key = (item.id, item.role)
            if key in seen:
                raise ValueError(f"duplicate component: {item.id} as {item.role}")
            seen.add(key)
        return value


class ParamSpec(BaseModel):
    """One parameter of a composite asset — the thing a reuser may change.

    Without this contract a forked case is inert: nobody knows which fields are
    safe to vary, within what range, or which must stay as the author fixed
    them.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Parameter name, as used by the recipe.")
    type: str = Field(default="string", description="One of: " + ", ".join(PARAM_TYPES) + ".")
    required: bool = False
    default: Any | None = None
    enum: list[Any] = Field(
        default_factory=list,
        description="Allowed values; implies type 'enum' when non-empty.",
    )
    minimum: float | None = None
    maximum: float | None = None
    scope: str = Field(
        default="reusable",
        description="reusable (a reuser may change it) or fixed (must not be changed).",
    )
    target: str | None = Field(
        default=None,
        description="Where it lands in the DAG, e.g. 'step1.params.year'.",
    )
    description: str | None = None

    @field_validator("enum")
    @classmethod
    def _enum_not_empty_strings(cls, value: list[Any]) -> list[Any]:
        """``enum`` entries must not be blank strings — usually a typo."""
        for item in value:
            if isinstance(item, str) and not item.strip():
                raise ValueError("params.enum must not contain empty strings")
        return value

    @model_validator(mode="after")
    def _coherent_range(self) -> ParamSpec:
        """``minimum`` must not exceed ``maximum``."""
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError(
                f"param '{self.name}': minimum {self.minimum} > maximum {self.maximum}"
            )
        return self


class ParamsSection(BaseModel):
    """The reusable parameter contract of a composite asset."""

    model_config = ConfigDict(extra="forbid")

    params: list[ParamSpec] = Field(default_factory=list)

    @field_validator("params")
    @classmethod
    def _unique_params(cls, value: list[ParamSpec]) -> list[ParamSpec]:
        """Parameter names are unique within a card."""
        seen: set[str] = set()
        for item in value:
            if not item.name or not item.name.strip():
                raise ValueError("params[].name must not be empty")
            if item.name in seen:
                raise ValueError(f"duplicate param: {item.name}")
            seen.add(item.name)
        return value

    def reusable_names(self) -> list[str]:
        """Names a reuser is allowed to override."""
        return [p.name for p in self.params if p.scope == "reusable"]

    def fixed_names(self) -> list[str]:
        """Names pinned by the author."""
        return [p.name for p in self.params if p.scope == "fixed"]


class RecipeRefSection(BaseModel):
    """Pointer from a card to the executable recipe (DAG) behind it.

    The card stays a facade: the steps live in the recipe, the run lives in a
    task graph, and the produced files live under the run's outputs.
    """

    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(
        description="Address of the recipe, e.g. 'recipe://geonexus/sdg-15-3-1@1.0.0'."
    )
    version: str | None = Field(default=None, description="Semantic version, when not in the id.")
    entrypoint: str | None = Field(
        default=None, description="Step to start from; defaults to the recipe's entry step."
    )
    data_snapshot: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Data versions this solution was authored against, e.g. "
            "{'geokg': '2026.09.1'} — so a replay can tell drift from a real change."
        ),
    )


# --------------------------------------------------------------------------- #
# GeoCard
# --------------------------------------------------------------------------- #
class MetadataSection(BaseModel):
    """Resource Basis + Multilingual (ISO MD_Metadata). System-managed (SYS):
    filled by the generation/revision tools, never shown to callers."""

    model_config = ConfigDict(extra="forbid")

    provider: Party | None = Field(default=None, description="Metadata Provider.")
    created: str | None = Field(default=None, description="Metadata Timestamp (creation).")
    revised: str | None = Field(default=None, description="Metadata Timestamp (last revision).")
    revision: int | None = Field(default=None, ge=1, description="Monotonic card revision.")
    digest: str | None = Field(default=None, description="sha256 of the disclosed card.")
    previous_digest: str | None = None
    standard: str | None = Field(default=None, description="'ISO 19115-1:2014 / GeoCard 1.1'.")
    scope: str | None = Field(default=None, description="MD_ScopeCode hierarchy level.")
    locale: Locale | None = Field(default=None, description="Default Language.")
    other_locales: list[Locale] | None = None


class CitationSection(BaseModel):
    """Citation (CI_Citation): identifiers, edition, dates, parties, links."""

    model_config = ConfigDict(extra="forbid")

    identifiers: list[Identifier] | None = Field(default=None, description="Citation IDs.")
    edition: str | None = Field(default=None, description="Resource version / edition.")
    dates: list[CitationDate] | None = None
    responsible: list[Party] | None = Field(default=None, description="Responsible Party.")
    online: list[OnlineResource] | None = Field(default=None, description="Online Resource.")
    references: list[str] | None = Field(default=None, description="Bibliographic Reference.")


class LocalizedText(BaseModel):
    """Multilingual Display strings for one locale (PT_FreeText)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = None
    tags: list[str] | None = None


class SizeSection(BaseModel):
    """Resource Size."""

    model_config = ConfigDict(extra="forbid")

    bytes: int | None = Field(default=None, ge=0)
    features: int | None = Field(default=None, ge=0, description="Feature / row count.")
    width: int | None = Field(default=None, ge=0)
    height: int | None = Field(default=None, ge=0)
    dimensions: dict[str, int] | None = None


class FieldSpec(BaseModel):
    """Field Information: one attribute of vector / tabular data."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: str | None = None
    description: str | None = None
    unit: str | None = None
    nullable: bool | None = None
    semantics: Semantics | None = None


class ExecutionSection(BaseModel):
    """Execution Mode of an operator."""

    model_config = ConfigDict(extra="forbid")

    mode: str | None = Field(default=None, description="sync | async | batch | stream.")
    timeout_s: float | None = Field(default=None, ge=0)
    idempotent: bool | None = None
    deterministic: bool | None = None


class QuotaSection(BaseModel):
    """Quota & Limits declared by the resource owner."""

    model_config = ConfigDict(extra="forbid")

    requests_per_minute: int | None = Field(default=None, ge=1)
    daily_requests: int | None = Field(default=None, ge=1)
    max_payload_bytes: int | None = Field(default=None, ge=1)
    max_concurrency: int | None = Field(default=None, ge=1)


class ConstraintsSection(BaseModel):
    """Restriction Info (MD_LegalConstraints / MD_SecurityConstraints)."""

    model_config = ConfigDict(extra="forbid")

    access: list[str] | None = Field(default=None, description="MD_RestrictionCode values.")
    use: list[str] | None = Field(default=None, description="MD_RestrictionCode values.")
    use_limitations: list[str] | None = None
    quota: QuotaSection | None = None


class MaintenanceSection(BaseModel):
    """Maintenance Info (MD_MaintenanceInformation)."""

    model_config = ConfigDict(extra="forbid")

    frequency: str | None = Field(default=None, description="MD_MaintenanceFrequencyCode.")
    scope: str | None = Field(default=None, description="MD_ScopeCode.")
    next_update: str | None = None
    notes: list[str] | None = None
    contacts: list[Party] | None = None


class FormatSpec(BaseModel):
    """MD_Format."""

    model_config = ConfigDict(extra="forbid")

    name: str
    version: str | None = None
    media_type: str | None = None


class TransferOptions(BaseModel):
    """MD_DigitalTransferOptions."""

    model_config = ConfigDict(extra="forbid")

    online: list[OnlineResource] | None = None
    size_bytes: int | None = Field(default=None, ge=0)
    units: str | None = None


class DistributionSection(BaseModel):
    """Distribution Info (MD_Distribution)."""

    model_config = ConfigDict(extra="forbid")

    distributors: list[Party] | None = None
    formats: list[FormatSpec] | None = None
    transfer: list[TransferOptions] | None = None


class GeoCard(BaseModel):
    """Machine-readable identity, capability and contract description
    for a geospatial asset."""

    model_config = ConfigDict(extra="allow")

    geocard_version: str = Field(default="1.0", description="GeoCard spec version.")
    id: str = Field(description="Stable unique identifier of the asset.")
    type: str = Field(
        description=("One of: data, model, skill, agent, workflow, knowledge, compute.")
    )
    name: str = Field(description="Human-readable display name.")
    description: str = Field(description="Free-text description.")

    tags: list[str] = Field(default_factory=list)
    knowledge_refs: list[str] = Field(
        default_factory=list,
        description="External ontology/evidence identifiers; references, never copied graphs.",
    )

    @field_serializer("knowledge_refs")
    def _serialize_knowledge_refs(self, value: list[str]) -> list[str] | None:
        return value or None

    spatial: SpatialSection | None = None
    temporal: TemporalSection | None = None
    bands: list[Band] = Field(default_factory=list)
    inputs: list[IOField] = Field(default_factory=list)
    outputs: list[IOField] = Field(default_factory=list)
    capabilities: list[Capability] = Field(default_factory=list)
    access: AccessSection | None = None
    provenance: ProvenanceSection | None = None
    license: Any | None = None  # str (SPDX) or LicenseField
    compliance: ComplianceSection | None = None
    trust: TrustSection | None = None
    runtime: RuntimeSection | None = None
    interface: InterfaceSection | None = None
    rendering: RenderingSection | None = None
    # Composition of a solution (type: workflow / case-style cards). Additive in
    # 1.x: cards written before these sections existed stay valid untouched.
    composition: CompositionSection | None = None
    params: ParamsSection | None = None
    recipe_ref: RecipeRefSection | None = None
    # GeoCard 1.1: ISO 19115-1-aligned modules (GeoCard_Explained). All optional;
    # "mandatory" is a publication profile (geonexus.geocard.profile), not schema.
    metadata: MetadataSection | None = None
    citation: CitationSection | None = None
    topic_categories: list[str] | None = None
    i18n: dict[str, LocalizedText] | None = None
    size: SizeSection | None = None
    fields: list[FieldSpec] | None = None
    execution: ExecutionSection | None = None
    constraints: ConstraintsSection | None = None
    maintenance: MaintenanceSection | None = None
    distribution: DistributionSection | None = None
    extensions: dict[str, dict[str, Any]] | None = None

    # --- serialisation ------------------------------------------------------ #
    def to_dict(self) -> dict[str, Any]:
        """Return a plain JSON-compatible dictionary of this card.

        Unset (``None``) fields are omitted — including None values produced
        by field serializers (pydantic's ``exclude_none`` does not strip
        those) — so the result conforms to the strict per-section schema.
        """
        return _strip_none_values(self.model_dump(exclude_none=True))

    def to_yaml(self) -> str:
        """Serialize the card to YAML."""
        return yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True)

    def to_json(self) -> str:
        """Serialize the card to JSON."""
        return json.dumps(self.to_dict(), indent=2)

    def save(self, path: str) -> GeoCard:
        """Persist the card to a YAML or JSON file (format by extension)."""
        if path.endswith(".json"):
            payload = self.to_json()
        else:
            payload = self.to_yaml()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(payload)
        logger.info("Saved GeoCard '%s' to %s", self.id, path)
        return self

    # --- validation --------------------------------------------------------- #
    # Intentionally shadows pydantic v2's deprecated legacy classmethod
    # `validate` with an instance method; the type override is deliberate.
    def validate(self) -> GeoCard:  # type: ignore[override]
        """Validate this card against the official GeoCard JSON Schema.

        Raises :class:`GeoCardValidationError` when the card is invalid.
        Returns ``self`` for chaining.
        """
        from .validator import validate_card_schema

        report = validate_card_schema(self.to_dict())
        if not report.valid:
            raise GeoCardValidationError(report.errors)
        return self

    @classmethod
    def validate_data(cls, data: dict[str, Any]) -> dict[str, Any]:
        """Validate a raw dictionary against the official GeoCard schema."""
        from .validator import validate_card_schema

        report = validate_card_schema(data)
        if not report.valid:
            raise GeoCardValidationError(report.errors)
        return data

    # --- loading ------------------------------------------------------------ #
    @classmethod
    def load(cls, path: str) -> GeoCard:
        """Load a GeoCard from a YAML or JSON file."""
        from .loader import load_geocard

        return load_geocard(path)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GeoCard:
        """Build a GeoCard from a dictionary, tolerating JSON-style input."""
        return cls.model_validate(data)

    def capability_names(self) -> list[str]:
        """Return the list of capability names declared by this card."""
        return [c.name for c in self.capabilities]

    def band_names(self) -> list[str]:
        """Return the list of band names declared by this card."""
        return [b.name for b in self.bands]

    def component_ids(self) -> list[str]:
        """Return the ids of the assets this composite card references."""
        return [c.id for c in self.composition.components] if self.composition else []

    def reusable_param_names(self) -> list[str]:
        """Return the parameter names a reuser may override."""
        return self.params.reusable_names() if self.params else []

    def fixed_param_names(self) -> list[str]:
        """Return the parameter names the author pinned."""
        return self.params.fixed_names() if self.params else []

    @field_validator("capabilities", mode="before")
    @classmethod
    def _coerce_capabilities(cls, value: Any) -> Any:
        """Accept plain strings or objects for capabilities (schema allows both)."""
        if value is None:
            return value
        coerced = []
        for item in value:
            if isinstance(item, str):
                coerced.append({"name": item})
            else:
                coerced.append(item)
        return coerced

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"GeoCard(id={self.id!r}, type={self.type!r}, name={self.name!r})"
