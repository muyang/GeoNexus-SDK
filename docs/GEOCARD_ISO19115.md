# GeoCard 1.1 and ISO 19115

> Design and tooling for GeoCard 1.1. It follows GeoCard_Explained (modules ×
> disclosure tiers) and is aligned with ISO 19115-1:2014 (encoded as ISO 19115-3 XML).
> Code: `geonexus.geocard` (Core) and `geonexus.register.generate` (onboarding profile).

## 1. Design in one page

GeoCard_Explained defines a GeoCard as *a capability card for a resource,
designed for agent-driven invocation*. It has three ideas: **one card for every
resource**, **modules** (mandatory, type-specific, optional), and **disclosure
tiers** (L1 discover, L2 invoke, L3 everything else, SYS system-only). ISO 19115
already standardizes most of what the modules contain. GeoCard 1.1 adopts ISO's
element semantics and code lists wherever ISO has them, and adds what ISO lacks
for agent invocation: execution mode, variable semantics, quota and
authentication.

Six decisions follow from thinking the doc through:

1. **"Mandatory" is a publication profile, not schema.** Every 1.1 module is
   optional in the JSON Schema, so 1.0 cards stay valid and serialize byte for
   byte as before. `geonexus.geocard.profile.assess` enforces the mandatory
   modules when a card is *published*. It reports three separate answers:
   - `discoverable`: L1 is complete, so the card can be found and shortlisted;
   - `invocable`: the technical contract is complete;
   - `publishable`: no errors remain.

   A missing subject category hurts discovery, not invocation. A missing CRS
   blocks invocation, not discovery.
2. **Tiers are data, not prose.** `geonexus.geocard.disclosure.TIERS` maps every
   card path to L1, L2, L3 or SYS. `geo.describe` serves `disclosure: L1|L2|L3`.
   SYS fields never leave the node, and every view is still a schema-valid card.
3. **Three versions, kept apart as ISO keeps them apart:**

   | Version | Field | ISO element | Who changes it |
   |---|---|---|---|
   | Card revision | `metadata.revision` (SYS) | `MD_Metadata.dateInfo` (revision) | the revision tool, on every change |
   | Resource edition | `citation.edition` | `CI_Citation.edition` | the owner, when the resource changes |
   | Contract version | `interface.version` (L2) | — | the revision tool: breaking bumps MAJOR, compatible bumps MINOR |

   A description fix is a new card revision but neither a new resource edition
   nor a new contract.
4. **Revisions are classified by what they do to an existing caller:**
   - `breaking`: an existing caller can fail, e.g. a new required input, a
     removed output or field, a changed CRS or type, a shrunken extent, or a
     stricter licence, auth, sensitivity or quota;
   - `compatible`: additive or loosening changes;
   - `editorial`: L3 only;
   - `none`: SYS only.

   At the registry, editorial and compatible revisions apply immediately.
   Breaking ones wait for review while **the approved revision keeps being
   served**, so callers never see an unreviewed contract.
5. **Observed or declared, never invented.** Generators copy what a source
   states. `finalize` fills only system or derivable fields, and lists every
   path it wrote. Heuristic values, such as subject categories inferred from
   keywords, are *suggestions* and are written only when accepted.
6. **One extension mechanism.** Namespaced blocks live under `extensions`
   (`x-<name>` or reverse-DNS). The existing top-level `x-geonexus` block is
   recognized as the legacy form of `extensions["x-geonexus"]`, and its
   contract-bearing keys (`input_schema`, `output_schema`, `columns`) keep their
   L1 tier. `x-geonexus.revision` maps to `citation.edition`.

## 2. Where this SDK deviates from GeoCard_Explained (and why)

| Item | GeoCard_Explained | This SDK | Reason |
|---|---|---|---|
| Restriction Info (auth, licence, quota) | L2 in the English diagram, L3 in the Chinese one | **L2** | The diagrams disagree. These fields decide whether a call can succeed, which is L2's definition. |
| Citation (responsible party, contact, links, references) | SYS | **L3** | Licences such as CC-BY oblige callers to credit the responsible party, so whom to cite cannot be system-only. |
| Multilingual Display | SYS | **L1** | Localized names and tags must be discoverable in an inclusive network. |
| Protocol Endpoint | L3 | L3 (kept) | GeoMCP routes calls, so callers never need the raw URL. This is consistent with pushdown. |
| Distribution Info | SYS | SYS (kept) | Data stays where it is; distribution is the owner's business. |

## 3. Disclosure tiers (generated from `TIERS`)

| Path | Tier | Module | GeoCard_Explained tier | Why this SDK differs |
|---|---|---|---|---|
| `metadata` | SYS | Resource Basis |  |  |
| `metadata.locale` | L3 | Resource Identification: Default Language |  |  |
| `metadata.other_locales` | L3 | Multilingual |  |  |
| `citation` | L3 | Citation | SYS | Attribution: licences such as CC-BY oblige callers to credit the responsible party, so whom to cite cannot be system-only. |
| `citation.identifiers` | L1 | Resource Identification: Citation ID |  |  |
| `topic_categories` | L1 | Resource Identification: Subject Category |  |  |
| `tags` | L1 | Operator Capability Semantics: Capability Tags |  |  |
| `knowledge_refs` | L1 | Variable Semantics |  |  |
| `i18n` | L1 | Multilingual: Multilingual Display | SYS | Localized names/tags must be discoverable for an inclusive network; hiding them limits discovery to one language. |
| `spatial` | L2 | Data Spatiotemporal Info |  |  |
| `temporal` | L2 | Data Spatiotemporal Info |  |  |
| `size` | L2 | Data Spatiotemporal Info: Resource Size |  |  |
| `bands` | L1 | Data Resource Content: Band Information |  |  |
| `fields` | L1 | Data Resource Content: Field Information |  |  |
| `rendering` | L3 | Data Resource Content |  |  |
| `inputs` | L1 | Operator Technical Contract: Input Contract |  |  |
| `outputs` | L1 | Operator Technical Contract: Output Contract |  |  |
| `execution` | L1 | Operator Technical Contract: Execution Mode |  |  |
| `capabilities` | L1 | Operator Capability Semantics: Capability Tags |  |  |
| `access` | L2 | Restriction Info |  |  |
| `access.protocol` | L3 | Operator Technical Contract: Protocol Endpoint |  |  |
| `access.endpoint` | L3 | Operator Technical Contract: Protocol Endpoint |  |  |
| `interface` | L2 | Operator Technical Contract |  |  |
| `runtime` | L2 | Operator Technical Contract |  |  |
| `params` | L2 | Operator Technical Contract |  |  |
| `composition` | L2 | Operator Technical Contract |  |  |
| `recipe_ref` | L2 | Operator Technical Contract |  |  |
| `license` | L2 | Restriction Info: License & Copyright |  |  |
| `constraints` | L2 | Restriction Info |  | GeoCard_Explained's two diagrams disagree (L2 vs L3); auth, licence and quota decide whether a call can succeed, so L2. |
| `compliance` | L2 | Restriction Info |  |  |
| `trust` | L1 | Discovery signal |  |  |
| `provenance` | L3 | Citation / lineage |  |  |
| `maintenance` | SYS | Maintenance Info |  |  |
| `distribution` | SYS | Distribution Info |  |  |
| `extensions` | L3 | Other Extensions |  |  |
| `x-geonexus` | L3 | Other Extensions |  |  |
| `x-geonexus.input_schema` | L1 | Operator Technical Contract: Input Contract |  |  |
| `x-geonexus.output_schema` | L1 | Operator Technical Contract: Output Contract |  |  |
| `x-geonexus.columns` | L1 | Data Resource Content: Field Information |  |  |
| `x-geonexus.content_digest` | L2 | Resource identity |  |  |
| `x-geonexus.artifact_sha256` | L2 | Resource identity |  |  |
| `x-geonexus.model_id` | L2 | Operator Technical Contract |  |  |
| `x-geonexus.backends` | L2 | Operator Technical Contract |  |  |
| `x-geonexus.planning` | L2 | Operator Technical Contract |  |  |
| `x-geonexus.capacity_observation` | SYS | Observed state |  |  |

## 4. ISO 19115 crosswalk (generated from `CROSSWALK`)

| GeoCard path | ISO 19115-1 element | GeoCard_Explained module |
|---|---|---|
| `id` | MD_Metadata.metadataIdentifier | Resource Identification: Resource ID |
| `metadata.provider` | MD_Metadata.contact (CI_Responsibility) | Resource Basis: Metadata Provider |
| `metadata.created / revised` | MD_Metadata.dateInfo (CI_Date creation / revision) | Resource Basis: Metadata Timestamp |
| `metadata.standard` | MD_Metadata.metadataStandard | Resource Basis |
| `metadata.scope / type` | MD_Metadata.metadataScope.resourceScope (MD_ScopeCode) | Resource Basis |
| `metadata.locale` | MD_Metadata.defaultLocale (PT_Locale) | Multilingual: Language / Country / Encoding |
| `metadata.other_locales + i18n` | MD_Metadata.otherLocale + PT_FreeText | Multilingual: Multilingual Display |
| `name` | MD_Identification.citation.title | Resource Identification |
| `description` | MD_Identification.abstract | Resource Description / Operator Description |
| `citation.identifiers` | CI_Citation.identifier (MD_Identifier) | Resource Identification: Citation ID |
| `citation.edition` | CI_Citation.edition | Citation |
| `citation.dates` | CI_Citation.date (CI_Date) | Citation |
| `citation.responsible` | CI_Citation.citedResponsibleParty (CI_Responsibility) | Citation: Responsible Party / Contact |
| `citation.online` | CI_Citation.onlineResource (CI_OnlineResource) | Citation: Online Resource |
| `citation.references` | MD_Identification.additionalDocumentation | Citation: Bibliographic Reference |
| `topic_categories` | MD_DataIdentification.topicCategory (MD_TopicCategoryCode) | Resource Identification: Subject Category |
| `tags / capabilities` | MD_Identification.descriptiveKeywords (MD_Keywords) | Capability Tags |
| `spatial.crs` | MD_Metadata.referenceSystemInfo (MD_ReferenceSystem) | Data: Coordinate Reference System |
| `spatial.bbox` | EX_Extent.geographicElement (EX_GeographicBoundingBox) | Data: Spatiotemporal Extent |
| `spatial.vertical` | EX_Extent.verticalElement (EX_VerticalExtent) | Data: Spatiotemporal Extent |
| `temporal.start / end` | EX_Extent.temporalElement (EX_TemporalExtent, gml:TimePeriod) | Data: Spatiotemporal Extent |
| `spatial.resolution` | MD_Identification.spatialResolution (MD_Resolution.distance) | Data: Spatiotemporal Resolution |
| `temporal.interval` | MD_Identification.temporalResolution (TM_Duration) | Data: Spatiotemporal Resolution |
| `size` | MD_DigitalTransferOptions.transferSize / MD_GridSpatialRepresentation | Data: Resource Size |
| `bands` | MD_CoverageDescription.attributeGroup.attribute (MD_Band / MI_Band) | Data: Band Information |
| `fields` | MD_FeatureCatalogueDescription (+ ISO 19110 feature catalogue) | Data: Field Information |
| `inputs / outputs` | SV_OperationMetadata.parameters (SV_Parameter, direction in/out) | Operator: Input / Output Contract |
| `access.protocol / endpoint` | SV_OperationMetadata.distributedComputingPlatform / connectPoint | Operator: Protocol Endpoint |
| `interface.type` | SV_ServiceIdentification.serviceType | Operator Technical Contract |
| `execution.mode` | (GeoCard; no ISO 19119 element) | Operator: Execution Mode |
| `inputs[].semantics / bands[].semantics` | (GeoCard; MD_Band.units for unit only) | Variable Semantics |
| `license` | MD_LegalConstraints.reference / useConstraints = licence | Restriction: License & Copyright |
| `constraints.access / use` | MD_LegalConstraints.accessConstraints / useConstraints (MD_RestrictionCode) | Restriction Info |
| `constraints.use_limitations` | MD_Constraints.useLimitation | Restriction Info |
| `compliance.sensitivity` | MD_SecurityConstraints.classification (MD_ClassificationCode) | Restriction Info |
| `constraints.quota` | (GeoCard; no ISO element) | Restriction: Quota & Limits |
| `access.auth` | (GeoCard; no ISO element) | Restriction: Authentication & Authorization |
| `maintenance.frequency` | MD_MaintenanceInformation.maintenanceAndUpdateFrequency | Maintenance: Update Frequency |
| `maintenance.scope` | MD_MaintenanceInformation.maintenanceScope (MD_Scope) | Maintenance: Maintenance Scope |
| `maintenance.notes` | MD_MaintenanceInformation.maintenanceNote | Maintenance: Maintenance Notes |
| `distribution.distributors` | MD_Distribution.distributor (MD_Distributor) | Distribution Info |
| `distribution.formats` | MD_Distribution.distributionFormat (MD_Format) | Distribution: Format & Media |
| `distribution.transfer` | MD_Distribution.transferOptions (MD_DigitalTransferOptions) | Distribution: Transfer Options |
| `provenance.lineage` | MD_Metadata.resourceLineage (LI_Lineage.statement) | Citation / lineage |
| `extensions` | (GeoCard only) | Other Extensions |

Rows marked *(GeoCard …)* have no ISO element. They round-trip through the
card, not through ISO XML. Field-level attribute detail belongs to an ISO 19110
feature catalogue, which the export references but does not inline.

## 5. Tools

| Stage | Tool | Notes |
|---|---|---|
| Generate | `geonexus card generate SOURCE` / `geonexus.register.generate.generate` | Sources: GeoTIFF, GeoJSON, CSV, URL, STAC, OpenAPI operation, MCP tool, OGC process, ISO 19115-3 / 19139 XML, existing card. Infers field types; converts degree resolution to metres (reported as approximate). |
| Enrich | `geonexus.geocard.enrich.finalize` | Core and stdlib-only. Fills SYS and derivable fields and maps legacy `x-geonexus` keys. Never overwrites. |
| Assess | `geonexus card assess` / `geonexus.geocard.profile.assess` | Each finding carries its module, path, tier and `autofix`, so humans, CI and repair agents read the same list. |
| Disclose | `geonexus card disclose --level L1` / `geo.describe {"disclosure": "L1"}` | |
| Diff / revise | `geonexus card diff`, `geonexus card revise` / `geonexus.geocard.revision` | Digest over L1–L3 only, so SYS bookkeeping never makes a revision. |
| ISO | `geonexus card export-iso`, `geonexus card import-iso` / `geonexus.geocard.iso19115` | Import reads 19115-3 and 19139 (most CSW catalogues), refuses DTDs and entities, and is size-limited. |
| Publish | `geonexus card publish --registry URL --node-url URL` / `RegistryClient.publish` | Registers the card, or submits a revision. `GeoNode.advertise` now does the same; it used to skip changed cards. |
| Review | `PUT /cards/{id}`, `GET /cards/{id}/revisions`, `POST /cards/{id}/revision/approve\|reject` | A public registry holds every revision for review. |

## 6. Limits

- The ISO export follows ISO 19115-3 element names and order and is checked by
  tests, but it is **not validated against the official XSDs** here, because
  they need network access. Validate with a schema-aware tool before submitting
  to an ISO catalogue.
- JSON Schema compatibility of `x-geonexus.input_schema` / `output_schema` is not
  analysed: any change to them is classified as breaking until reviewed.
- Subject-category suggestions are keyword heuristics. They are never written
  without `--accept-suggestions`.
