"""GeoCard disclosure tiers (GeoCard_Explained: "A Three-Tier Disclosure Model").

======  ===========================================================================
L1      Content disclosure / capability tags — enough to discover and shortlist
L2      Technical contract / spatiotemporal validation — enough to invoke correctly
L3      Everything else that is documented — never blocks L1 or L2
SYS     System management only — never exposed to callers
======  ===========================================================================

Tiers are cumulative (an L2 view contains L1). :data:`TIERS` is the single
source of truth: one row per card path, with the tier GeoCard_Explained
assigns and — where this SDK deliberately deviates — the reason. Every view
keeps the five schema-required keys so it stays a schema-valid GeoCard.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

L1, L2, L3, SYS = "L1", "L2", "L3", "SYS"
LEVELS = (L1, L2, L3)
_ORDER = {L1: 1, L2: 2, L3: 3, SYS: 4}

#: Always present: a view must remain a schema-valid card (identity, not disclosure).
IDENTITY = ("geocard_version", "id", "type", "name", "description")
IDENTITY_TIER = L1


@dataclass(frozen=True)
class TierRule:
    path: str  # dotted path; a longer path overrides a shorter one
    tier: str
    module: str  # GeoCard_Explained module
    doc_tier: str | None = None  # tier in GeoCard_Explained, when this SDK differs
    reason: str = ""


TIERS: tuple[TierRule, ...] = (
    # -- Mandatory: Resource Basis / Multilingual (system-managed) ----------- #
    TierRule("metadata", SYS, "Resource Basis"),
    TierRule("metadata.locale", L3, "Resource Identification: Default Language"),
    TierRule("metadata.other_locales", L3, "Multilingual"),
    # -- Mandatory: Resource Identification ---------------------------------- #
    TierRule(
        "citation",
        L3,
        "Citation",
        SYS,
        "Attribution: licences such as CC-BY oblige callers to credit the "
        "responsible party, so whom to cite cannot be system-only.",
    ),
    TierRule("citation.identifiers", L1, "Resource Identification: Citation ID"),
    TierRule("topic_categories", L1, "Resource Identification: Subject Category"),
    TierRule("tags", L1, "Operator Capability Semantics: Capability Tags"),
    TierRule("knowledge_refs", L1, "Variable Semantics"),
    TierRule(
        "i18n",
        L1,
        "Multilingual: Multilingual Display",
        SYS,
        "Localized names/tags must be discoverable for an inclusive network; "
        "hiding them limits discovery to one language.",
    ),
    # -- Type-specific: Data ------------------------------------------------- #
    TierRule("spatial", L2, "Data Spatiotemporal Info"),
    TierRule("temporal", L2, "Data Spatiotemporal Info"),
    TierRule("size", L2, "Data Spatiotemporal Info: Resource Size"),
    TierRule("bands", L1, "Data Resource Content: Band Information"),
    TierRule("fields", L1, "Data Resource Content: Field Information"),
    TierRule("rendering", L3, "Data Resource Content"),
    # -- Type-specific: Operator --------------------------------------------- #
    TierRule("inputs", L1, "Operator Technical Contract: Input Contract"),
    TierRule("outputs", L1, "Operator Technical Contract: Output Contract"),
    TierRule("execution", L1, "Operator Technical Contract: Execution Mode"),
    TierRule("capabilities", L1, "Operator Capability Semantics: Capability Tags"),
    TierRule("access", L2, "Restriction Info"),
    TierRule("access.protocol", L3, "Operator Technical Contract: Protocol Endpoint"),
    TierRule("access.endpoint", L3, "Operator Technical Contract: Protocol Endpoint"),
    TierRule("interface", L2, "Operator Technical Contract"),
    TierRule("runtime", L2, "Operator Technical Contract"),
    TierRule("params", L2, "Operator Technical Contract"),
    TierRule("composition", L2, "Operator Technical Contract"),
    TierRule("recipe_ref", L2, "Operator Technical Contract"),
    # -- Optional: Restriction Info ------------------------------------------ #
    TierRule("license", L2, "Restriction Info: License & Copyright"),
    TierRule(
        "constraints",
        L2,
        "Restriction Info",
        reason="GeoCard_Explained's two diagrams disagree (L2 vs L3); "
        "auth, licence and quota decide whether a call can succeed, so L2.",
    ),
    TierRule("compliance", L2, "Restriction Info"),
    TierRule("trust", L1, "Discovery signal"),
    TierRule("provenance", L3, "Citation / lineage"),
    # -- Optional: Maintenance / Distribution (system-managed) --------------- #
    TierRule("maintenance", SYS, "Maintenance Info"),
    TierRule("distribution", SYS, "Distribution Info"),
    # -- Other Extensions ----------------------------------------------------- #
    TierRule("extensions", L3, "Other Extensions"),
    # The legacy top-level block used by registration / node factory / admission.
    # Equivalent to extensions["x-geonexus"], but some of its keys carry the
    # operator contract and must stay visible at the tier GeoCard_Explained gives them.
    TierRule("x-geonexus", L3, "Other Extensions"),
    TierRule("x-geonexus.input_schema", L1, "Operator Technical Contract: Input Contract"),
    TierRule("x-geonexus.output_schema", L1, "Operator Technical Contract: Output Contract"),
    TierRule("x-geonexus.columns", L1, "Data Resource Content: Field Information"),
    TierRule("x-geonexus.content_digest", L2, "Resource identity"),
    TierRule("x-geonexus.artifact_sha256", L2, "Resource identity"),
    TierRule("x-geonexus.model_id", L2, "Operator Technical Contract"),
    TierRule("x-geonexus.backends", L2, "Operator Technical Contract"),
    TierRule("x-geonexus.planning", L2, "Operator Technical Contract"),
    TierRule("x-geonexus.capacity_observation", SYS, "Observed state"),
)

_RULES = {rule.path: rule for rule in TIERS}


def tier_of(path: str) -> str:
    """Tier of a dotted card path; unknown paths are L3 (documented, non-blocking)."""
    parts = path.split(".")
    for end in range(len(parts), 0, -1):
        rule = _RULES.get(".".join(parts[:end]))
        if rule is not None:
            return rule.tier
    return IDENTITY_TIER if parts[0] in IDENTITY else L3


def _visible(tier: str, level: str, include_system: bool) -> bool:
    if tier == SYS:
        return include_system
    return _ORDER[tier] <= _ORDER[level]


def disclose(card: Any, level: str = L3, *, include_system: bool = False) -> dict[str, Any]:
    """A view of ``card`` (GeoCard or dict) at disclosure ``level``.

    ``include_system=True`` adds SYS fields; only the node owner / registry
    administration should ask for it.
    """
    if level not in LEVELS:
        raise ValueError(f"disclosure level must be one of {LEVELS}, got {level!r}")
    data = card.to_dict() if hasattr(card, "to_dict") else copy.deepcopy(dict(card))
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key in IDENTITY:
            out[key] = value
            continue
        if isinstance(value, dict) and any(r.startswith(key + ".") for r in _RULES):
            sub = {
                k: v
                for k, v in value.items()
                if _visible(tier_of(f"{key}.{k}"), level, include_system)
            }
            if sub:
                out[key] = sub
        elif _visible(tier_of(key), level, include_system):
            out[key] = value
    return out


def strip_system(card: Any) -> dict[str, Any]:
    """Everything a caller may see (L3 view): the default for ``geo.describe``."""
    return disclose(card, L3)


def deviations() -> list[TierRule]:
    """Rules where this SDK's tier differs from GeoCard_Explained, with reasons."""
    return [r for r in TIERS if r.doc_tier is not None or r.reason]
