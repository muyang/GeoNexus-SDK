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
| C5 | **Error code registry.** `2000`–`2004` are core. Every other code has exactly one owning class (§7). | `geonexus.geomcp.error_code_owner` |
| C6 | **Data sovereignty.** Discovery and registration move *descriptions*, never asset data. A node MUST NOT export data except as the result of an authorized execution. | registry design (`docs/FEDERATION.md`) |
| C7 | **Security floor.** State-changing methods (`geo.execute`, `geo.invoke`, every non-`geo.*` extension method) MUST require an authenticated caller whenever the node is reachable beyond loopback. File egress MUST be authenticated the same way. Discovery MAY stay open. | `geonexus.geomcp.security` (§9) |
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
| G2 | `GeoMCPServer` mixes all three tiers: 16 constructor parameters (auth, governance, GAAG, pushdown, recipes, models, artifacts) and 14 function-level imports into L1/L2 packages. | `src/geonexus/geomcp/server.py` | **Done in 1.2:** every L1/L2 feature is a `GeoMCPExtension` in its owning package (§8). The server has no upward imports left; the constructor arguments are deprecated shims. Remaining debt (in `geonode`) is frozen in `KNOWN_UPWARD_IMPORTS`. |
| G3 | Feature advertisement is ad hoc and partly unconditional. `capabilities()["v2"]` reports `pushdown: True, federation: True` regardless of configuration, and features are spread over five keys (`v2`, `model_invocation`, `recipe_planning`, `operations`, …). | `GeoMCPServer.capabilities` | **Done in 1.2:** capability manifest (§7). Each flag reflects the node's configuration. The legacy keys keep their historic values until 2.0. |
| G4 | Error codes `2005`–`2013` belong to profiles but share the flat core space. The protocol contract is still `1.0.0` with 5 codes. | `contracts/VERSION`, `geonexus.geomcp.protocol` | **Owners recorded in 1.2:** each existing code belongs to exactly one class (`error_code_owner`). The `2000`–`2099` block is frozen: only Core may add codes there. New profile codes get blocks of 100 from `2100`. `2900`–`2999` is reserved for vendors. Contract 1.1.0 adds vectors per class (`contracts/conformance/index.json`), executed by Python CI. |
| G5 | `docs/API_STABILITY.md` freezes ~20 packages, including experimental ones (`agent`, `gaag`, `ggihs`, `web`). | `docs/API_STABILITY.md` | **Done in 1.2:** a tier · stability column. Names listed before 1.2 keep their 1.x guarantee; the column governs new names and the next MAJOR. |
| G6 | The security floor is opt-in. With no `api_keys`, `geo.execute` is open, and `/artifact` serves any file under the process CWD. | `geomcp/http.py` | **Done in 1.2:** C7 is enforced at bind time and per request (§9). |
| G7 | Only skills have an extension point (the `PLUGIN_ENTRY_POINT_GROUP` entry-point group). Methods, adapters and policies do not. | `geonexus.geonode.discover_plugin_entry_points` | **Done in 1.2:** the `EXTENSION_ENTRY_POINT_GROUP` entry-point group (§8). |

## 6. Migration (non-breaking within 1.x)

1. **1.1.x**: dependency floor fixed and enforced; layering guard test; this document.
2. **1.2** (done):
   - capability manifest and `conforms_to` (G3);
   - error-code owners and allocation rules (G4);
   - stability column (G5);
   - extension point, with every L1/L2 feature moved into an extension (G2, G7);
   - per-class conformance vectors, contract 1.1.0;
   - C7 enforced (G6).
   The last is a **deliberate behaviour change inside 1.x**: a keyless node
   no longer starts on a non-loopback host, and keyless nodes refuse remote
   writes. `--insecure` / `allow_insecure=True` restores the old behaviour
   explicitly.
3. **2.0**: remove the deprecated `GeoMCPServer` constructor arguments and
   attribute shims, and the legacy capability keys. Optionally split
   distributions (`geonexus-core`, `geonexus-node`, `geonexus-ext-*`) once the
   import boundaries have held for a release.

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
                 "enabled": false, "methods": [], "params": ["pushdown_spec"],
                 "error_codes": [2008]}
  },
  "security": {"write_auth": "none", "remote_writes": "loopback_only"}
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
- `security.write_auth` reports whether state-changing methods need credentials;
  `security.remote_writes` says how writes from other machines are treated
  (`authenticated`, `loopback_only` or `open_insecure`). This is the observable half of C7.
- Versions are `MAJOR.MINOR`. A claim satisfies a requirement when the MAJOR
  versions are equal and the claimed MINOR is at least the required one.
- Clients SHOULD call `geonexus.geomcp.conforms_to` (or
  `GeoMCPClient.conforms_to`) instead of reading keys directly. It also judges
  nodes that predate the manifest from their legacy keys. Their `v2.pushdown`
  and `v2.federation` flags are unconditional and therefore only best-effort.
- Adding a class, method or GeoNexus error code without listing its owner in
  `CONFORMANCE_CLASSES` fails `tests/test_capability_manifest.py`.

## 8. Extension point (1.2)

Every Profile/Extension feature of a node is a `GeoMCPExtension`
(`geonexus.geomcp.extensions`). The Core server runs the hooks and imports none
of the feature packages:

| Built-in | Class | Lives in | Configure with |
|---|---|---|---|
| `recipe` | `RecipeExtension` | `geonexus.recipe.extension` | `registry=` |
| `model` | `ModelExtension` | `geonexus.model.extension` | `backend=` |
| `pushdown` | `PushdownExtension` | `geonexus.federation.extension` | `registry_url=`, `forward_api_key=`, `forward_timeout=`, `defaults=` |
| `federation` | `FederationExtension` | `geonexus.federation.extension` | (none) |
| `operations` | `OperationsExtension` | `geonexus.operations.extension` | `governance=` |
| `contract-binding` | `ContractBindingExtension` | `geonexus.gaag.extension` | `registry=` |

- Built-ins are listed as import strings (`BUILTIN_EXTENSIONS`) and loaded on
  first use. One that cannot be imported, because an extra is missing, is
  reported in `geo.health` → `extensions` and in `extension_status`. Its
  requests get the class's documented error, e.g. `2009
  federation_not_available`. A request field owned by a missing class is never
  silently ignored.
- `server.configure_extension("recipe", registry=...)` replaces the deprecated
  `GeoMCPServer(recipe_registry=...)`. The old constructor arguments and
  attributes still work and emit `DeprecationWarning`.
  `GeoMCPServer(builtin_extensions=False)` gives a Core-only node.
- `geo.execute` hook order: `wrap`, then `route` (delegation), then `resolve`
  (federation), then the core contract gate, then `admit` (pushdown decision,
  contract binding), then the skill. `ExecutionState.annotations` is merged into
  the result.

**Third-party extensions** subclass `GeoMCPExtension`, override
`conformance_class()`, and register under the `EXTENSION_ENTRY_POINT_GROUP`
entry-point group. `GeoNode` loads them at start.
A broken extension is reported, never fatal. Rules, enforced by `check_extension`:

- tier `extension` only;
- method names not under the reserved `geo.` prefix;
- error codes in `2900`–`2999`;
- built-in class names cannot be redefined.

Their methods count as writes under C7.

## 9. Security floor C7 (1.2)

`geonexus.geomcp.security` enforces it in two layers:

1. **Bind time.** `GeoMCPServer.run`, `GeoNode.run`, `GeoNode.start_in_thread`,
   `geonexus node start` and `geonexus mcp serve` refuse a non-loopback host
   (`0.0.0.0`, `::`, a LAN IP, any hostname) when no write credentials exist.
   They raise `InsecureBindError`, or the CLI exits with code 2.
2. **Request time.** However the app is served (for example `uvicorn` on
   `create_app()`), a keyless node answers writes from a non-loopback client
   with `2011` / HTTP 401 (`reason: remote_write_requires_auth`). The same
   applies to `/artifact` and to the MCP HTTP bridge.

Credentials are `api_keys` / `api_key_principals` / node governance, or on the
CLI `--api-key KEY` (repeatable) or `GEONEXUS_NODE_API_KEYS=k1,k2`.
`--insecure` / `allow_insecure=True` is the explicit, logged override for a
trusted network or an authenticating proxy. Use it only when a proxy you
control does the authentication: behind a proxy on the same host, every request
arrives from loopback. The node then advertises `remote_writes: open_insecure`.
Discovery and unknown methods (`-32601`) are answered before any auth decision.
