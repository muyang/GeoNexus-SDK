# API Stability Policy (v1.0)

As of the **1.0.0** release the following is the public, stable API of the
GeoNexus SDK. Anything not listed here is internal and may change without
notice (`_`-prefixed names, private modules, import paths under
`geonexus.*.server` internals).

## Stable public API

The **Tier · stability** column follows [LAYERING.md](LAYERING.md) and applies
from **1.2** on:

- **stable**: additive changes only within a MAJOR release; deprecate first, remove
  no earlier than the next MAJOR.
- **provisional**: the shape is settled, but new names may still change in a MINOR
  release after one release of deprecation.
- **experimental**: new names may change or disappear in any MINOR release.

Names that this table already listed in 1.0–1.1.x **keep the 1.x deprecation
guarantee** whatever their package's column says. The column governs names
added from 1.2 onward, and what the next MAJOR promises.

| Module | Tier · stability | Exported names |
|--------|------------------|----------------|
| `geonexus.geocard` | core · stable | `GeoCard`, `GeoCardBuilder`, `GeoCardError`, `GeoCardValidationError`, `ContractValidator`, `ContractResult`, `SchemaReport`, `validate_card_schema`, `load_geocard`, `load_geocard_dict`, `load_many`, section models (`SpatialSection`, `TemporalSection`, `Band`, `IOField`, `Capability`, `AccessSection`, `ProvenanceSection`, `LicenseField`, `ComplianceSection`, `TrustSection`, `RuntimeSection`, `RenderingSection`, `ComponentRef`, `CompositionSection`, `ParamSpec`, `ParamsSection`, `RecipeRefSection`), vocabularies (`COMPONENT_ROLES`, `PARAM_TYPES`, `PARAM_SCOPES`, `VISIBILITY_LEVELS`, `GATING_ROLES`, `DEFAULT_VISIBILITY`), visibility inheritance (`VisibilityReport`, `normalize_visibility`, `compose_visibility`, `effective_visibility`, `invisible_components`), builder methods `GeoCardBuilder.component|composition_template|param|recipe`, `GeoCard.component_ids|reusable_param_names|fixed_param_names` |
| `geonexus.geomcp` | core · stable | `GeoMCPServer`, `GeoMCPClient`, `GeoMCPClientError`, `GeoMCPDispatcher`, `GeoMCPProtocolError`, `PROTOCOL_VERSION`, `GeoMCPRequest`, `GeoMCPResponse`, `GeoMCPError`, `ExecuteParams`, `DescribeParams`, `PlanParams`, `SpatialContext`, `TemporalContext`, `build_request`, `build_response`, `make_request_id`, `parse_request`, error-code constants (`PARSE_ERROR` … `EXECUTION_FAILED`, `RECIPE_NOT_FOUND`, `RECIPE_PARAM_INVALID`); client methods `GeoMCPClient.plan`, `GeoMCPClient.describe(recipes=…)`; capability manifest (1.2): `CONFORMANCE_CLASSES`, `ConformanceClass`, `MANIFEST_VERSION`, `TIERS`, `build_manifest`, `conforms_to`, `error_code_owner`, `GeoMCPClient.conforms_to`, `GeoMCPServer.conformance_manifest`; extension point (1.2, provisional): `GeoMCPExtension`, `ExecutionState`, `ExtensionError`, `BUILTIN_EXTENSIONS`, `EXTENSION_ENTRY_POINT_GROUP`, `discover_extension_entry_points`, `load_extensions`, `GeoMCPServer.add_extension`, `GeoMCPServer.extension`, `GeoMCPServer.extensions`, `GeoMCPServer.configure_extension`; security floor (1.2): `geonexus.geomcp.security.InsecureBindError`, `geonexus.geomcp.security.require_secure_bind`, `geonexus.geomcp.security.is_loopback`; GeoCard 1.1 lifecycle (1.2, provisional): `geonexus.geocard.disclosure.disclose`, `geonexus.geocard.disclosure.TIERS`, `geonexus.geocard.profile.assess`, `geonexus.geocard.enrich.finalize`, `geonexus.geocard.revision.revise`, `geonexus.geocard.revision.diff_cards`, `geonexus.geocard.revision.card_digest`, `geonexus.geocard.iso19115.to_iso19115_xml`, `geonexus.geocard.iso19115.from_iso_xml`, `geonexus.geocard.iso19115.CROSSWALK`, `geonexus.register.generate.generate`, `RegistryClient.publish`, `RegistryClient.revise`, `RegistryClient.revisions`, `RegistryClient.approve_revision`, `RegistryClient.reject_revision` |
| `geonexus.review` | core · stable | `STATUS_PENDING`, `STATUS_APPROVED`, `STATUS_REJECTED`, `REVIEW_STATUSES` (the review vocabulary shared by cards and recipes) |
| `geonexus.recipe` | profile · stable | `Recipe`, `RecipeStep`, `RecipeOutput`, `RecipeError`, `RecipeValidationError`, `RecipeParamError`, `RECIPE_VERSION`, `STEP_KINDS`, `RECIPE_ADDRESS_RE`, `parse_recipe_address`, `format_recipe_address`, `load_recipe`, `load_recipe_dict`, `parse_recipe_file`, `save_recipe`, `materialize`, `deliverables`, `resolve_params`, `coerce_param_value`, `PARAM_TEMPLATE_RE`, `RunPlan`, `RecipeRegistry`, `RecipeEntry`, `RecipeConflict`, `RecipeNotFound`, `RecipeAmbiguous`, `version_key`, `STATUSES` |
| `geonexus.geonode` | core · stable | `GeoNode` (constructor accepts a recipe registry), `RunningServer`, `GeoNodeError`, `DuplicateEntryError`, `EntryNotFoundError`, `GeoCardRegistry`, `SkillRegistry`, `LocalRuntime`, `Skill`, `SkillContext` |
| `geonexus.registry` | profile · stable | `RegistryServer`, `RegistryClient`, `RegistryClientError`, `RegistryStore`, `RegistryFederator`, `RegistryEntry`, `RegistrySearchResult`, `SkillDescriptor`, `SkillEntry`, status constants (`STATUS_PENDING`, `STATUS_APPROVED`, `STATUS_REJECTED`, `REVIEW_STATUSES`, re-exported from `geonexus.review`); client methods `RegistryClient.approve`, `RegistryClient.reject`, `RegistryClient.register`, `RegistryClient.list_cards`, and the recipe surface `RegistryClient.register_recipe`, `RegistryClient.list_recipes`, `RegistryClient.get_recipe`, `RegistryClient.approve_recipe`, `RegistryClient.reject_recipe`, `RegistryClient.fork_recipe`, `RegistryClient.unregister_recipe`; server `/cards/{id}/approve|reject`, `/recipes`, `/recipes/{address}`, `/recipes/{address}/approve|reject`, `/recipes/fork` |
| `geonexus.federation` | profile · provisional | `FederatedGeoMCPClient`, `FederatedExecutionError` |
| `geonexus.agent` | extension · experimental | `Goal`, `GoalStep`, `Plan`, `PlanStep`, `GeoAgentPlanner`, `PlanExecutor`, `run_goal`, `ExecutionError`, `LLMConfig`, `LLMGoalPlanner`, `plan_from_text`, `plan_from_text_with_registry`, `PlanReflector`, `ReflectiveExecutor`, `ReflectionAdvice`, `ReflectionError`, `evaluate_plan`, action constants (`ACTION_RETRY`, `ACTION_REPLACE`, `ACTION_SKIP`, `ACTION_ABORT`), `DEFAULT_MAX_REFLECTIONS` |
| `geonexus.gaag` | extension · experimental | `GAAGContract`, `GAAGContractSpec`, `GAAGError`, `GAAGRegistry`, `ContractGate`, `ContractGateResult`, `RasterScanner`, `VectorScanner`, `scan_asset_to_contract`, `scan_raster`, `scan_vector`, `embed_card`, `embed_text`, `cosine_similarity`, `FeatureEmbedder`, `CONTRACT_SCHEMAS`, `ContractSchema`, `ContractCheckResult`, `detect_asset_type`, `validate_contract`, `contract_coverage`, `scan_temporal`, `scan_volume3d`, `scan_pointcloud`, `scan_statistical`, `scan_text`, and the **report contract** (V1.1): `REPORT_ASSET_TYPE`, `REPORT_MEDIA_TYPES`, `REPORT_SOURCE_FIELDS`, `DATA_COMPONENT_ROLES`, `ReportContractSource`, `scan_report`, `report_card_from_run`, `report_contract`, `validate_report`, `register_report_contract` |
| `geonexus.ggihs` | extension · experimental | `GGIHSService` |
| `geonexus.resource` | profile · provisional | `ComputeCapability`, `ResourceMatch`, `ResourceError`, `match_resource`, `resolve_compute_capabilities`, `parse_memory` |
| `geonexus.metadata` | profile · stable | `inspect_raster`, `raster_stats`, `raster_to_geocard` |
| `geonexus.web` | extension · experimental | `WebConfig`, `JWTConfig`, `BearerAuth`, `APIKeyAuth`, `AuthError`, `create_token`, `decode_token`, `create_web_router`, `create_web_app`, `run_web`, `TaskManager`, `Task`, `TaskNotFoundError`, `TaskNotCancellableError`, `LoginRequest`, `LoginResponse`, `ExecuteRequest`, `GoalRequest`, `TaskResponse`, state constants (`QUEUED`, `RUNNING`, `DONE`, `FAILED`, `CANCELLED`) |
| `geonexus.adapters` | profile · stable | `import_stac_item`, `fetch_stac_item`, `stac_item_to_geocard`, `geocard_to_stac_item`, `geocard_to_stac_catalog`, `save_stac_item`, `fetch_ogc_collection`, `fetch_ogc_feature`, `fetch_ogc_process`, `list_ogc_collections`, `list_ogc_processes`, `ogc_collection_to_geocard`, `ogc_feature_to_geocard`, `ogc_process_to_geocard`, `fetch_ogc_coverage_metadata`, `fetch_coverage_range`, `parse_coveragejson`, `coverage_to_geotiff`, `OgcProcessExecutor`, `make_ogc_process_skill`, `make_ogc_process_handler`, `register_ogc_process_skill`, `list_ogc_record_collections`, `fetch_ogc_record`, `list_ogc_records`, `ogc_record_collection_to_geocard`, `ogc_record_to_geocard`, `list_ogc_tilesets`, `fetch_ogc_tileset`, `ogc_tileset_to_geocard`, `list_ogc_styles`, `fetch_ogc_style`, `ogc_style_to_geocard`, `ogc_visualization_to_geocards`, `fetch_wms_capabilities`, `list_wms_layers`, `wms_layer_to_geocard`, `fetch_wmts_capabilities`, `list_wmts_layers`, `wmts_layer_to_geocard`, and their error types (`StacAdapterError`, `OgcAdapterError`, `OgcCoverageError`, `OgcProcessExecutionError`, `OgcLegacyError`) |
| `geonexus.mcp_adapter` | profile · stable | `create_mcp_server`, `create_streamable_http_app`, `run_stdio`, `run_http` |
| `geonexus.mcp_client` | profile · stable | `MCPToolClient`, `MCPTool`, `MCPClientError` |
| `geonexus.geotask` | profile · provisional | `GeoTask`, `TaskKind`, `TaskState`, `TaskError`, `TaskIO`, `TaskResult`, `RetryPolicy`, `ResourceRequirement`, `GpuRequirement`, `ERROR_RETRYABLE`, `TaskStore`, `JsonTaskStore`, `TaskNotFound`, `EventHistoryGone`, `TaskGraph`, `TaskGraphError`, `ExecutionBackend`, `ExecutionContext`, `BackendCapabilities`, `TaskOutcome`, `Handle`, `LocalBackend`, `TaskRunner`, `RunReport`, `make_local_runner`, `DEFAULT_LEASE_SECONDS`, `Scheduler`, `Reservation`, `Capacity`, `Occupancy`, `AdmissionResult`, state/event constants (`INITIAL_STATE`, `TERMINAL_STATES`, `TRANSITIONS`, `TASK_CREATED`, `TASK_STATE_CHANGED`, `TASK_PROGRESS`, `TASK_OUTPUT`, `TASK_FAILED`, `TASK_CANCELLED`, `EVENT_TYPES`) |
| `geonexus.model` | profile · provisional | `ModelInvocation`, `ModelOutcome`, `ModelProvider`, `ModelError`, `InferenceProvider`, `BatchProvider`, `ModelBackend`, `invoke_model`, `choose_provider`, `validate_inputs`, `validate_outputs` |
| CLI | tooling · provisional | `geonexus version`, `card validate|inspect|import-stac|import-ogc|import-ogc-process|import-ogc-coverage|import-ogc-records|import-ogc-tiles|import-ogc-legacy|export-stac`, `recipe validate|inspect|plan|register|search|fork`, `node start`, `registry start|register|search|sync|skill`, `skill list`, `inspector`, `agent run|ask`, `mcp run|serve|import`, `ggihs start`, `task list|show|events|reconcile`, `demo *`, `init` |

## Versioning & compatibility

- **Semantic Versioning.** `MAJOR.MINOR.PATCH`. Breaking changes only in a
  MAJOR release.
- **Backward compatibility.** Cards written against the 0.1 schema remain
  valid (schema `geocard_version` accepts both `0.1` and `1.0`). GeoMCP
  requests built per this protocol remain valid; the protocol version is
  advertised in `geo.capabilities`.
- **Deprecation policy.** A public name may be deprecated in any release;
  removal happens no earlier than the **next MAJOR** release. Deprecations
  are announced in `CHANGELOG.md` and logged with `DeprecationWarning` when
  practical.
- **Protocol stability.** The original GeoMCP method set (`geo.capabilities`,
  `geo.describe`, `geo.execute`, `geo.health`), the JSON-RPC 2.0 envelope and
  the error code registry are frozen for the 1.x line; additions go through
  capability negotiation (`geo.capabilities` → `methods`). `geo.invoke`
  (Phase 3, see `docs/MODEL.md`) is such an **additive** extension: clients
  that do not know it ignore it, nodes that do not implement it answer with
  the JSON-RPC `METHOD_NOT_FOUND` (-32601) error. No existing method's
  semantics changed.

## What is NOT stable

- `geonexus.geonode.node.RunningServer` internals, anything prefixed `_`,
  implementation modules not listed above, and the exact wire format of
  non-protocol HTTP endpoints of internal services (registry/ggihs internal
  JSON shapes may evolve within 1.x with additive changes only where
  practical).
