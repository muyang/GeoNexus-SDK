# GeoMCP specification (v1.0)

GeoMCP is the **geospatial interaction protocol** of GeoNexus — an
*MCP-compatible geospatial extension layer*: a lightweight **JSON-RPC 2.0**
protocol with geospatial context. The protocol is transport-independent;
the canonical transport for the SDK is HTTP (FastAPI), with stdio via the
official MCP bridge.

**Normative status:** this document, together with the conformance vector
suite in `tests/conformance/` (transport-independent request/response
cases), is the GeoMCP specification. The method set, JSON-RPC envelope and
error code registry are **frozen for the 1.x line** — additions are
negotiated via `geo.capabilities` → `methods`, not by overloading existing
methods. `PROTOCOL_VERSION` is `1.0.0`.

## 0. Version negotiation

- The server advertises `protocol`/`version` in `geo.capabilities` and
  `geo.health`.
- Clients SHOULD check the advertised version and MAY refuse servers with an
  incompatible major version; within the same major version, additive
  changes are tolerated.

## 1. Transport

- `POST /geomcp` — JSON-RPC dispatch (the only endpoint a client needs).
- `GET /health` — plain health payload (`{"status": "ok", ...}`).
- `GET /capabilities` — plain capability payload (same content as
  `geo.capabilities`).

Default address: `http://127.0.0.1:8787`.

Transport binding: requests are HTTP `POST`s with `Content-Type:
application/json`; responses are `application/json`. HTTP status is `200`
for valid JSON-RPC (including most error responses); malformed request bodies
return `400` with a JSON-RPC parse-error response. Since contract 1.1.0, auth
and quota errors carry the same HTTP status wherever they arise: `2011` →
`401` (`403` when only a scope is missing), `2010` → `429`. The body is always
the full JSON-RPC envelope, so clients should read `error.code`.

Security floor C7 ([LAYERING.md §9](LAYERING.md#9-security-floor-c7-12)): a
node without write credentials answers writes and `/artifact` from
non-loopback clients with `2011` / `401` (`reason: remote_write_requires_auth`),
and refuses to bind a non-loopback host unless started with `--insecure`.
Discovery stays open, and unknown methods get `-32601` before any auth decision.
Extension methods outside `geo.*` count as writes. The protocol layer
(`GeoMCPDispatcher`) is transport-independent — HTTP is one binding, and the
MCP bridge is another.

## 1a. V2 additions (additive, negotiated via capabilities)

The 1.x method set and error codes are frozen; V2 extends them **additively**:

- `geo.execute` params MAY carry `contract_binding` (a GAAG contract id).
  When present, the node MUST verify it through the ContractGate double check
  (semantic similarity + contract consistency) **before** execution. Failure to
  verify — including "node has no GAAG registry" and "contract not found" —
  MUST return error **2007** (`CONTRACT_BINDING_REJECTED`) with the gate result
  as data; it is never silently ignored.
- `geo.capabilities` advertises `"v2": {"contract_binding": <bool>}` so clients
  negotiate instead of guessing.
- `geo.execute` params MAY carry `pushdown_spec`
  (`{"strategy": "local"|"migrate"|"push"|"auto", "data_bytes"?, "bandwidth_bps"?,
  "remote_queue_s"?}`). Semantics (normative):
  * `local` (and its alias `migrate`) — execute on the receiving node; data
    transfer cost is borne and recorded.
  * `push` — execute on the node owning the referenced GeoCards via one-hop
    delegation. Unresolvable owner (no registry binding / unknown card /
    multi-owner split) MUST return **2008** (`PUSHDOWN_UNRESOLVED`).
  * `auto` — compare `data_bytes/bandwidth_bps` (pull) against `remote_queue_s`
    (push); the cheaper side wins. Missing estimates MUST fall back to `local`
    with a `missing-estimates` reason — servers never invent numbers to decide.
  * The decision, both estimates and the reasons MUST appear in the execution
    result under `pushdown` (explainability is part of the contract).
  * An unknown `strategy` value is **2004** (`INVALID_ARGUMENT`).
- `geo.execute` params MAY carry `federated_sources`: cross-registry card
  references of the form `<registry_url>#<card_id>`. Resolution is **one-hop**
  (the remote registry answers with card + owning node; recursive chaining is
  carried by registry-to-registry sync, not by the execution plane), deduplicated,
  and accepts **approved** entries only. Resolved cards participate in contract
  gating like local cards; provenance (source, card, owner, registry) MUST appear
  in the result under `federated`, including on delegated results. Their owners
  feed the pushdown owner table. Any resolution failure — malformed source,
  unreachable registry, unknown card, unapproved entry, schema-invalid card —
  MUST return **2009** (`FEDERATION_UNRESOLVED`); silent ignoring is forbidden.

## 1b. Capability manifest (1.2, additive)

`geo.capabilities` also returns `manifest_version`, `conformance`,
`conformance_classes` and `security`. These declare which conformance classes
(Core, Profiles, Extensions) the node can serve, using only flags derived from
its configuration. Clients negotiate with `geonexus.geomcp.conforms_to`. The
format and rules are in [LAYERING.md §7](LAYERING.md#7-capability-manifest-12).
The legacy `v2`, `model_invocation`, `recipe_planning` and `operations` keys
are unchanged.

## 2. JSON-RPC envelope

Requests:

```json
{
  "jsonrpc": "2.0",
  "id": "task-001",
  "method": "geo.execute",
  "params": { "...": "..." }
}
```

Responses (success):

```json
{ "jsonrpc": "2.0", "id": "task-001", "result": { "...": "..." } }
```

Responses (error):

```json
{
  "jsonrpc": "2.0",
  "id": "task-001",
  "error": { "code": 2001, "message": "Skill not found: x", "data": { "available": [] } }
}
```

Error codes:

| Code   | Meaning                          |
|--------|----------------------------------|
| -32700 | Parse error                      |
| -32600 | Invalid request                  |
| -32601 | Method not found                 |
| -32602 | Invalid params                   |
| -32603 | Internal error                   |
| 2000   | Contract not satisfied           |
| 2007   | Contract binding rejected (V2)   |
| 2008   | Pushdown unresolved (V2)         |
| 2009   | Federation unresolved (V2)         |
| 2001   | Skill not found                  |
| 2002   | GeoCard not found                |
| 2003   | Execution failed                 |
| 2004   | Invalid argument (e.g. missing required skill input) |
| 2005   | Recipe not found (recipe)        |
| 2006   | Recipe param invalid (recipe)    |
| 2010   | Quota exceeded (operations)      |
| 2011   | Authorization required (operations; also C7) |
| 2012   | Idempotency conflict (operations) |
| 2013   | Invocation pending (operations)  |

Each code has exactly one owning conformance class (`error_code_owner`). The
`2000`–`2099` block is frozen, new class codes are allocated in blocks of 100
from `2100`, and `2900`–`2999` is reserved for third-party extensions.
Since 1.2, a missing required skill input returns `2004`, as contract 1.0.0
always specified; earlier SDKs returned `-32602`.

## 3. Methods

### `geo.capabilities`

Params: `{}`. Result: protocol surface — `protocol`, `version`, `node`,
`methods`, `tools`, `resources`, `skills`, `geocards`.

Result schema:

```json
{
  "protocol": "geomcp",
  "version": "1.0.0",
  "node": "local-node",
  "methods": ["geo.capabilities", "geo.describe", "geo.execute", "geo.health"],
  "tools": [{"name": "…", "description": "…", "input_schema": {…}, "output_schema": {…}}],
  "resources": ["…"],
  "skills": [{"name": "…", "description": "…", "input_schema": {…}, "output_schema": {…}, "geocard_id": "…"}],
  "geocards": ["…"]
}
```

### `geo.health`

Params: `{}`. Result: `{"status": "ok", "node": ..., "version": ..., "time": ...}`.

### `geo.describe`

Params:

```json
{ "geocards": ["sentinel-2-amazon"], "skills": ["ndvi-analysis"] }
```

Params schema: `{"geocards": {"type": ["array", "null"], "items": {"type": "string"}}, "skills": {"type": ["array", "null"], "items": {"type": "string"}}}`.
Either key optional; omitted means "all". Result:
`{"geocards": [...card dicts...], "skills": [...skill dicts...]}`.

Since contract 1.2.0, `disclosure` (`"L1"` | `"L2"` | `"L3"`, default `"L3"`)
selects the GeoCard disclosure tier: L1 is enough to discover, L2 to invoke, L3
is everything documented. System-managed (SYS) fields such as
`metadata.provider`, `maintenance` and `distribution` are never returned. An
unknown level is `-32602`. See [GEOCARD_ISO19115.md](GEOCARD_ISO19115.md).
Missing ids produce error 2002 (cards) or 2001 (skills).

### `geo.execute`

Params:

```json
{
  "skill": "ndvi-analysis",
  "geocards": ["sentinel-2-amazon"],
  "spatial":  { "bbox": [-73.9, -15.0, -44.0, 5.0], "crs": "EPSG:4326", "resolution": 10 },
  "temporal": { "start": "2020-01-01", "end": "2025-01-01", "interval": "P5D" },
  "params":   { "red": "/path/red.tif", "nir": "/path/nir.tif", "output": "/out/ndvi.tif" },
  "request_id": "task-001"
}
```

Result (shape produced by the runtime):

```json
{
  "status": "ok",
  "skill": "ndvi-analysis",
  "outputs": { "ndvi_raster": "/out/ndvi.tif", "stats": { "...": "..." } },
  "geocards": ["sentinel-2-amazon"],
  "executed_by": "local-runtime",
  "request_id": "task-001"
}
```

`geo.execute` params schema (normative):

```json
{
  "type": "object",
  "required": ["skill"],
  "properties": {
    "skill": {"type": "string"},
    "geocards": {"type": "array", "items": {"type": "string"}},
    "spatial": {
      "type": "object",
      "required": ["bbox"],
      "properties": {
        "bbox": {"type": "array", "minItems": 4, "items": {"type": "number"}},
        "crs": {"type": "string"},
        "resolution": {"type": "number"}
      }
    },
    "temporal": {
      "type": "object",
      "properties": {
        "start": {"type": "string"},
        "end": {"type": "string"},
        "interval": {"type": "string"}
      }
    },
    "params": {"type": "object"},
    "request_id": {"type": "string"}
  }
}
```

Execution result: `status: "ok"` plus `skill`, `outputs` (object), `geocards`,
`executed_by`, `request_id`. Contract failures and other refusals are
delivered as JSON-RPC errors (never as a `status` field).

## 4. Geospatial context

`spatial` and `temporal` are **first-class** in the protocol:

- `spatial.bbox` — `[west, south, east, north]` in `spatial.crs`.
- `spatial.crs` — default `EPSG:4326`.
- `spatial.resolution` — optional requested resolution (metres).
- `temporal.start` / `temporal.end` — ISO 8601 window.
- `temporal.interval` — optional sampling interval.

Before execution the node runs **contract validation** against every
referenced GeoCard: CRS compatibility, bbox intersection, temporal overlap,
band and resolution compatibility. A request outside the contract is refused
with error **2000** (`CONTRACT_NOT_SATISFIED`), including the failing
`reasons` in `error.data`.

## 5. Execution model

1. The client sends `geo.execute` to the node that owns the assets.
2. The node resolves the referenced GeoCards (registry/discovery).
3. The node validates the request against the cards' contracts.
4. The node's `LocalRuntime` looks up the skill, validates its required
   inputs and calls the skill handler with a `SkillContext` (request id,
   spatial/temporal context, resolved cards, workdir).
5. The handler computes (e.g. NDVI) and writes results locally — *the
   computation moved to the data, not the other way round*.
6. The node returns the result (paths + statistics) to the caller.

## 6. Python usage

```python
from geonexus.geomcp import GeoMCPClient

with GeoMCPClient("http://127.0.0.1:8787") as client:
    caps = client.capabilities()
    result = client.execute(
        skill="ndvi-analysis",
        geocards=["sentinel-2-amazon"],
        spatial={"bbox": [-73.9, -15.0, -44.0, 5.0], "crs": "EPSG:4326"},
        temporal={"start": "2020-01-01", "end": "2025-01-01"},
        params={"red": "red.tif", "nir": "nir.tif"},
    )
```

Errors surface as `GeoMCPClientError` with `.code` and `.message`; the client
handles request ids, timeouts and response validation internally.

## 7. Future: MCP adapter

The planned official MCP adapter will:

- expose GeoMCP methods as MCP tools (`geo_capabilities`, `geo_describe`,
  `geo_execute`, `geo_health`);
- translate MCP tool calls into GeoMCP JSON-RPC requests;
- map MCP resources onto GeoCards.

Because GeoMCP requests are plain JSON with explicit geospatial context, no
protocol redesign is needed.

## 8. Conformance — 两方独立验证

GeoMCP 协议的实现正确性由 **Java 和 Python 两方各自独立验证**：

### Python 侧（SDK）

运行 `tests/conformance/` 中的传输无关测试向量，验证 `GeoMCPDispatcher` 的
行为是否正确：

```bash
pytest tests/conformance/test_geomcp_conformance.py -v
```

这些向量直接测试 `GeoMCPDispatcher`（不经过 HTTP），因此同一个套件
可以验证任何传输绑定（HTTP、stdio、MCP bridge）。包含：

- 全部 4 个方法的成功形状，
- 5 个应用错误码（2000–2004）和协议错误码（−32700…−32603），
- id 回显和 `jsonrpc: "2.0"` 强制，
- 无效信封拒绝（−32600）。

### Java 侧（mgbackend 仓库）

使用 `geonexus-contracts/` 目录中的 OpenAPI 规范和 Mock 响应文件，
通过 `GeoMCPClientTest`（WireMock）验证客户端的正确性：

```bash
export GEONEXUS_CONTRACTS=./geonexus-contracts
mvn test
```

### 集成对齐

两边 CI 各自独立运行，不一致在集成测试时发现并修复。
跨仓库契约目录由部署环境提供；本仓库协议说明以本文和 `docs/API_STABILITY.md` 为准。
