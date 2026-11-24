# GeoNexus SDK Layering: Core · Profiles · Extensions

> Status: **proposed** (design + first enforcement slice). Keywords MUST / SHOULD /
> MAY follow RFC 2119. Enforced by `tests/test_layering.py`.

## 1. Why three tiers

GeoNexus wants to be **open** (any institution, any language can join), **secure**
(a node never becomes a data-egress hole) and **inclusive** (a small node with a
laptop and one GeoTIFF is a first-class peer). These goals conflict unless the SDK
says precisely which parts are mandatory for interoperability and which are not:

- If everything is mandatory, joining the network means adopting ~34k lines,
  FastAPI, quota ledgers and review workflows. That fails inclusiveness.
- If nothing is mandatory, two "GeoMCP nodes" may not interoperate. That fails openness.
- If security is optional, one misconfigured node damages trust for all. That fails security.

The model follows OGC API (Core + conformance classes), MCP (capability
negotiation) and Kubernetes (core API + CRDs). Each tier is defined by four
properties. Folder layout is only one of them.

| | **L0 Core** | **L1 Profiles** | **L2 Extensions** |
|---|---|---|---|
| Normative force | **MUST**, hard constraints | **SHOULD**, recommended and opt-in | **MAY**, free |
| Who must implement | every node and client, in any language | nodes claiming that profile | nobody |
| Stability | frozen per MAJOR; additive only | versioned per profile; additive within its MAJOR | `experimental` / `provisional`; may break in MINOR |
| Dependency floor | `pydantic`, `jsonschema`, `PyYAML` only | one named extra per profile | own extra / own distribution |
| Conformance | `tests/conformance/` vectors, required | per-profile vectors, required **if claimed** | none required |
| Discovery | implied by `protocol: geomcp` | advertised in `geo.capabilities` | advertised in `geo.capabilities` under its own id |

Rule of thumb: **Core constrains interoperability and safety, never implementation
choices.** Anything that only fixes *how* a node does something (storage, web
framework, scheduler, LLM) belongs in L1 or L2.

## 2. L0 Core: the hard constraints

The Core is deliberately small enough that the Java client (`java-client/`) or any
third-party implementation can conform to it.

| # | Constraint | Where it lives today |
|---|---|---|
| C1 | A GeoCard MUST validate against `schemas/geocard.schema.json`. Extension data MUST go under a namespaced key (proposed: `x-<ext-id>` or `extensions.<ext-id>`), never as a new bare top-level key. | `geonexus.geocard.validate_card_schema` |
| C2 | Transport-independent JSON-RPC 2.0 envelope with the frozen methods `geo.capabilities`, `geo.describe`, `geo.execute`, `geo.health`. | `geonexus.geomcp.GeoMCPDispatcher` |
| C3 | **Negotiate before use.** Every non-core method, field or behavior MUST be discoverable from `geo.capabilities`. Unknown methods MUST return `-32601`. Clients MUST ignore unknown capability keys. | `geonexus.geomcp.protocol` |
| C4 | **Contract gate.** `geo.execute` MUST run contract validation before any computation. Failure returns `2000 CONTRACT_NOT_SATISFIED`. | `geonexus.geocard.ContractValidator` |
| C5 | **Error code registry.** `2000`–`2004` are core. Each profile owns a registered range (§5). | `geonexus.geomcp.protocol` |
| C6 | **Data sovereignty.** Discovery and registration move *descriptions*, never asset data. A node MUST NOT export data except as the result of an authorized execution. | registry design (`docs/FEDERATION.md`) |
| C7 | **Security floor.** State-changing methods (`WRITE_METHODS`) MUST require an authenticated caller whenever the node listens on a non-loopback interface. File egress MUST be authenticated the same way. Discovery MAY stay open. | **gap**, see G6 |
| C8 | **Dependency floor.** `import geonexus.{geocard,geomcp,geonode,review}` MUST succeed with only the three core distributions installed. | `tests/test_layering.py` |

Core packages: `geocard`, `geomcp` (except its transport bindings `geomcp/http.py`
and `geomcp/client.py`), `geonode`, `review`.

## 3. L1 Profiles: recommended, opt-in, conformance-tested when claimed

A node either claims a profile or does not. If it claims one, it MUST pass that
profile's conformance vectors.

Some profiles change what a peer can ask a node to do over GeoMCP. These are
**wire profiles**: they are listed in the capability manifest (§7), so clients
can negotiate them. The others are **packaging profiles**: they decide how a
node is built or reached, and the manifest does not list them.

| Profile id | Kind | Packages | Extra | Notes |
|---|---|---|---|---|
| `recipe` | wire | `recipe`, `geotask` | core | `geo.plan` |
| `model` | wire | `model`, `resource` | `http` | `geo.invoke` |
| `pushdown` | wire | `geomcp` delegation, `registry` client | `http` | `geo.execute` routed to the data owner |
| `federation` | wire | `federation`, registry federation | `http` | `federated_sources` |
| `operations` | wire | `operations`, `admission`, `remediation` | `server` | tenancy, quota, idempotency, readiness |
| `http` | packaging | `geomcp/http.py`, `geomcp/client.py` | `server` / `http` | the reference transport binding |
| `mcp-bridge` | packaging | `mcp_adapter`, `mcp_client` | `mcp` | official MCP interop |
| `registry` | packaging | `registry`, `registration`, `register` | `server` | discovery service, review status |
| `adapters` | packaging | `adapters`, `metadata` | `geo` | STAC / OGC import/export |

## 4. L2 Extensions: free, explicitly unstable

`agent`, `cafe`, `gaag`, `kg`, `ggihs`, `web`, `market`, `security` (legal ontology),
`node_factory`, `planning`, `agent_contracts`. GAAG's `contract_binding` is the one
wire-visible extension; the manifest lists it as `contract-binding`, marked
`experimental`. These packages MAY change in any
MINOR release. They MUST NOT be imported by L0 code. They SHOULD reach the node
through a registered extension point and SHOULD NOT add constructor arguments to
`GeoMCPServer`.

## 5. Known gaps (measured on v1.1.4)

| # | Gap | Evidence | Remedy |
|---|---|---|---|
| G1 | The "lightweight core" install could not import GeoMCP. | `pip install geonexus-sdk` then `import geonexus.geomcp` failed with `No module named 'httpx'`. `geonode` failed the same way. | **Fixed in this slice.** FastAPI transport moved to `geomcp/http.py`; client imports httpx lazily; C8 is enforced by a test. |
| G2 | `GeoMCPServer` mixes all three tiers: 16 constructor parameters (auth, governance, GAAG, pushdown, recipes, models, artifacts) and 14 function-level imports into L1/L2 packages. | `src/geonexus/geomcp/server.py` | Replace these with injected `Protocol` interfaces registered as extensions. The debt is frozen in `KNOWN_UPWARD_IMPORTS` and may only shrink. |
| G3 | Feature advertisement is ad hoc and partly unconditional. `capabilities()["v2"]` reports `pushdown: True, federation: True` regardless of configuration, and features are spread over five keys (`v2`, `model_invocation`, `recipe_planning`, `operations`, …). | `GeoMCPServer.capabilities` | **Done in 1.2:** capability manifest (§7). Each flag reflects the node's configuration. The legacy keys keep their historic values until 2.0. |
| G4 | Error codes `2005`–`2013` belong to profiles but share the flat core space. The protocol contract is still `1.0.0` with 5 codes. | `contracts/VERSION`, `geonexus.geomcp.protocol` | **Owners recorded in 1.2:** each existing code belongs to exactly one class (`error_code_owner`). The `2000`–`2099` block is frozen: only Core may add codes there. New profile codes get blocks of 100 from `2100`. `2900`–`2999` is reserved for vendors. Still open: contract vectors per class (owned by the Java team). |
| G5 | `docs/API_STABILITY.md` freezes ~20 packages, including experimental ones (`agent`, `gaag`, `ggihs`, `web`). | `docs/API_STABILITY.md` | **Done in 1.2:** a tier · stability column. Names listed before 1.2 keep their 1.x guarantee; the column governs new names and the next MAJOR. |
| G6 | The security floor is opt-in. With no `api_keys`, `geo.execute` is open, and `/artifact` serves any file under the process CWD. | `geomcp/http.py` | Enforce C7: refuse to start on non-loopback hosts without credentials unless an explicit `--insecure` flag is given. |
| G7 | Only skills have an extension point (the `PLUGIN_ENTRY_POINT_GROUP` entry-point group). Methods, adapters and policies do not. | `geonexus.geonode.discover_plugin_entry_points` | Add a second entry-point group for extensions: an extension declares its id, tier, methods, error-code range and capability fragment. |

## 6. Migration (non-breaking within 1.x)

1. **1.1.x** (this slice): dependency floor fixed and enforced; layering guard test; this document.
2. **1.2**: capability manifest in `geo.capabilities` and client-side `conforms_to` (G3, **done**); error-code owners and allocation rules (G4, **done**); stability column (G5, **done**). Still open: per-profile conformance vectors.
3. **1.3**: extension interfaces (G7). `GeoMCPServer` constructor arguments for L1/L2 features become deprecated shims (G2). C7 becomes a warning.
4. **2.0**: C7 enforced; shims removed. Optionally split distributions (`geonexus-core`, `geonexus-node`, `geonexus-ext-*`) once the import boundaries have held for a release.

## 7. Capability manifest (1.2)

`geo.capabilities` now carries four additive keys, built from the single table
`geonexus.geomcp.CONFORMANCE_CLASSES`:

```json
{
  "manifest_version": "1.0",
  "conformance": ["core/1.0", "recipe/1.0", "federation/1.0"],
  "conformance_classes": {
    "recipe": {"version": "1.0", "tier": "profile", "stability": "stable",
               "enabled": true, "methods": ["geo.plan"], "params": [],
               "error_codes": [2005, 2006]},
    "pushdown": {"version": "1.0", "tier": "profile", "stability": "provisional",
                 "enabled": false, "methods": [], "params": ["pushdown"],
                 "error_codes": [2008]}
  },
  "security": {"write_auth": "none"}
}
```

Rules:

- `conformance` lists only the classes this node can serve **right now**:
  - `pushdown` needs a bound registry.
  - `federation` needs the HTTP client installed.
  - `recipe` needs a recipe registry.
  - `model` needs a model backend.
  - `operations` needs governance.
  - `contract-binding` needs a GAAG registry.
- `conformance_classes` lists every known class, including disabled ones, so a
  client can tell "not supported here" apart from "unknown to this SDK version".
- `security.write_auth` reports whether state-changing methods need credentials.
  This is the observable half of C7.
- Versions are `MAJOR.MINOR`. A claim satisfies a requirement when the MAJOR
  versions are equal and the claimed MINOR is at least the required one.
- Clients SHOULD call `geonexus.geomcp.conforms_to` (or
  `GeoMCPClient.conforms_to`) instead of reading keys directly. It also judges
  nodes that predate the manifest from their legacy keys. Their `v2.pushdown`
  and `v2.federation` flags are unconditional and therefore only best-effort.
- Adding a class, method or GeoNexus error code without listing its owner in
  `CONFORMANCE_CLASSES` fails `tests/test_capability_manifest.py`.
