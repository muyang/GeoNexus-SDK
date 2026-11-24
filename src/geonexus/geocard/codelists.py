"""ISO 19115-1:2014 code lists used by GeoCard 1.1.

Values are the ISO code-list identifiers (``CI_RoleCode``, ``MD_TopicCategoryCode``,
...), so a card maps onto ISO 19115-3 XML without translation tables. Only
standard library; shared by the JSON Schema generator, the model and the
ISO 19115 crosswalk.
"""

from __future__ import annotations

#: MD_TopicCategoryCode — high-level subject classification (Subject Category, L1).
TOPIC_CATEGORIES = (
    "farming",
    "biota",
    "boundaries",
    "climatologyMeteorologyAtmosphere",
    "economy",
    "elevation",
    "environment",
    "geoscientificInformation",
    "health",
    "imageryBaseMapsEarthCover",
    "intelligenceMilitary",
    "inlandWaters",
    "location",
    "oceans",
    "planningCadastre",
    "society",
    "structure",
    "transportation",
    "utilitiesCommunication",
    "extraTerrestrial",
    "disaster",
)

#: CI_RoleCode — function of a responsible party.
ROLES = (
    "resourceProvider",
    "custodian",
    "owner",
    "user",
    "distributor",
    "originator",
    "pointOfContact",
    "principalInvestigator",
    "processor",
    "publisher",
    "author",
    "sponsor",
    "coAuthor",
    "collaborator",
    "editor",
    "mediator",
    "rightsHolder",
    "contributor",
    "funder",
    "stakeholder",
)

#: CI_DateTypeCode — event a date refers to.
DATE_TYPES = (
    "creation",
    "publication",
    "revision",
    "expiry",
    "lastUpdate",
    "lastRevision",
    "nextUpdate",
    "unavailable",
    "inForce",
    "adopted",
    "deprecated",
    "superseded",
    "validityBegins",
    "validityExpires",
    "released",
    "distribution",
)

#: MD_MaintenanceFrequencyCode — Update Frequency.
MAINTENANCE_FREQUENCIES = (
    "continual",
    "daily",
    "weekly",
    "fortnightly",
    "monthly",
    "quarterly",
    "biannually",
    "annually",
    "asNeeded",
    "irregular",
    "notPlanned",
    "unknown",
    "periodic",
    "semimonthly",
    "biennially",
)

#: MD_ScopeCode — Maintenance Scope and metadata hierarchy level.
SCOPES = (
    "attribute",
    "attributeType",
    "collectionHardware",
    "collectionSession",
    "dataset",
    "series",
    "nonGeographicDataset",
    "dimensionGroup",
    "feature",
    "featureType",
    "propertyType",
    "fieldSession",
    "software",
    "service",
    "model",
    "tile",
    "metadata",
    "initiative",
    "sample",
    "document",
    "repository",
    "aggregate",
    "product",
    "collection",
    "coverage",
    "application",
)

#: MD_RestrictionCode — access / use constraints.
RESTRICTIONS = (
    "copyright",
    "patent",
    "patentPending",
    "trademark",
    "licence",
    "intellectualPropertyRights",
    "restricted",
    "otherRestrictions",
    "unrestricted",
    "licenceUnrestricted",
    "licenceEndUser",
    "licenceDistributor",
    "private",
    "statutory",
    "confidential",
    "SBU",
    "in-confidence",
)

#: CI_OnLineFunctionCode — what an online resource is for.
ONLINE_FUNCTIONS = (
    "download",
    "information",
    "offlineAccess",
    "order",
    "search",
    "completeMetadata",
    "browseGraphic",
    "upload",
    "emailService",
    "browsing",
    "fileAccess",
)

#: Execution Mode of an operator (GeoCard; ISO 19119 has no code list for it).
EXECUTION_MODES = ("sync", "async", "batch", "stream")

#: GeoCard type → MD_ScopeCode used as the ISO metadata hierarchy level.
TYPE_SCOPE = {
    "data": "dataset",
    "model": "model",
    "skill": "service",
    "agent": "application",
    "workflow": "application",
    "knowledge": "nonGeographicDataset",
    "compute": "collectionHardware",
}

#: GeoCard types that take the Data branch vs. the Operator branch of the
#: type-specific modules (GeoCard_Explained: "one branch per resource kind").
DATA_TYPES = frozenset({"data", "knowledge"})
OPERATOR_TYPES = frozenset({"model", "skill", "agent", "workflow"})
