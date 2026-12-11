# GeoNexus SDK Handbook

*SDK v1.1.4 · 2026-12-09 · [中文版](HANDBOOK_ZH.md)*

## About this handbook

This handbook takes you from zero to a working GeoNode. It explains what GeoNexus is, then shows how to package local data, models, operators and agents as GeoCards, run the automated checks, and connect the node to the Platform or GeoHarness.

| If you are… | Read |
| --- | --- |
| New to GeoNexus | Core concepts, How the pieces fit |
| A contributor with data, a model or compute to share | Install, Build a GeoNode, Turn local resources into GeoCards, Automated evaluation and review |
| A node operator going live | Broadcast the node, Connect to the Platform and GeoHarness, Security and operations checklist |

**Version covered:** GeoNexus SDK **v1.1.4**, the current release (Python 3.10 or later). Features still on the unreleased v1.2.0 branch are marked *v1.2.0 preview*; do not rely on them in production yet.

**Conventions:** shell commands assume macOS or Linux. Text in `<angle brackets>` is a value you choose. Nothing in this handbook asks you to put a secret in a file you commit.

## Core concepts

GeoNexus is a federated network: **data stays with its owner, and computation moves to the data.** Owners run GeoNodes, which describe what they hold in GeoCards and execute requests over GeoMCP. The Platform reviews and catalogues the cards; GeoHarness and other clients find and call them.

**GeoNexus** is the open, federated geospatial infrastructure as a whole. It is not a central data warehouse or a full GIS. There is no global archive: each node keeps its own data, decides who may use it, and returns only results. The design rule is called CAFE: *move computation to the data*.

**GeoCard** is the machine-readable identity card of one asset. It says what the asset is, what it can do, and what a request must satisfy before it runs. Every card has five required fields (`geocard_version`, `id`, `type`, `name`, `description`) and one of seven types:

| Card type | Describes | Example |
| --- | --- | --- |
| `data` | A dataset or table | A CSV of crop yields, a GeoJSON of districts |
| `skill` | An operator: a function that runs on the caller's input | NDVI, a statistical test |
| `model` | A trained or physical model with declared inputs, outputs and compute needs | A forecast model behind an HTTP service |
| `agent` | An AI agent or assistant capability | A planning agent |
| `workflow` | A multi-step method | A recipe that chains a model and a skill |
| `knowledge` | Reference knowledge | A methods note, a glossary |
| `compute` | CPU, memory or GPU capacity the node offers | 8 cores, 32 GB |

A card also carries contracts: input and output JSON Schemas, spatial extent and CRS, time range, licence, provenance and access. The SDK validates each card against `schemas/geocard.schema.json`, and a `ContractValidator` checks a request against the card before any computation starts. A card is static: review decisions, probe results and health live in separate records, never inside the card.

**GeoMCP** is the protocol a node speaks: JSON-RPC 2.0 over HTTP at `POST /geomcp`. Its core methods are `geo.capabilities`, `geo.describe`, `geo.execute` and `geo.health`, plus `geo.invoke` (models) and `geo.plan`. An adapter exposes the same capabilities as tools of the official **MCP** (Model Context Protocol), so ordinary AI assistants can call a node too.

**GeoNode** is a running node: the sovereign boundary where an owner's assets live and execute. It holds a card registry and a skill registry, serves GeoMCP, runs requests locally and answers `GET /health`. A node can supply **storage** (data cards), **operators and models** (skill and model cards) and **compute** (a compute card).

**Inventory and node factory.** An inventory (`node-inventory/1.0`) is the explicit list of resources a node offers and how each is bound to a file, function or service. The node factory (`geonexus.node_factory`, CLI `geonode-factory`) turns an inventory into GeoCards and a running GeoNode.

**Recipe** is a reusable, versioned method: `recipe://<namespace>/<name>@<semver>`. Its steps call cards in order and pass results along (`step://s1/forecasts`). The card says *what* a thing is; the recipe says *how to run* it.

**Registry, admission and readiness.** A node broadcasts a **NodeAnnouncement** (its cards and contracts, a revision number and a lease) to a registry. The SDK rates each node and resource with **readiness-v2**: grades A to D, or `not_ready`. An independent inspector probes the node, and a human administrator approves the node and each resource separately. A high score never approves anything by itself.

**Platform** is the GeoNexus web platform: a Java (RuoYi) backend with real accounts, organisations, the approval UI, probe jobs, budgets and the shared GeoCard catalogue. It hosts the governance protocol the SDK defines.

**GeoHarness** is the desktop AI-agent client. It reads the Platform's approved catalogue, plans tasks, and calls nodes over GeoMCP with the node credential kept in the user's private workspace. It never approves anything itself.

| Term | One line |
| --- | --- |
| ServiceBinding | Where and how a card is served: protocol, URL, tool name, owner node, credential reference |
| ServiceState | A probe result with a time and an expiry; stale state is not evidence |
| Evidence | A dated observation by an authenticated inspector about a specific card version |
| Revision | A node-wide counter; any change to a card, binding or file needs a new revision |
| ResultManifest | The record of a run: each step, node, resource version, and input and output digests |

## How the pieces fit

```mermaid
flowchart LR
  subgraph M[On your machine]
    R["Local resources<br/>files, functions, models, CPU"] --> I["Inventory<br/>what you offer"] --> F["Node factory<br/>writes GeoCards and tools"] --> N["GeoNode<br/>POST /geomcp, GET /health"]
  end
  subgraph P[On the Platform]
    G["Registry<br/>status: pending"] --> S["Rating and probes<br/>readiness A to D, sample calls"] --> H["Human review<br/>node and each resource"] --> C["Catalogue<br/>approved cards"]
  end
  N -- "announce: cards only, no data" --> G
  C -- "plan from approved cards" --> U["GeoHarness, Platform workbench"]
  U -- "geo.execute over GeoMCP + X-API-Key; only results return" --> N
```

Your files, code and models never leave your machine. Only the GeoCards travel to the Platform, where they are rated, probed and reviewed. GeoHarness and the Platform workbench plan from the approved catalogue and then call your node directly, so the computation runs where the data is and only results travel back.

The rest of this handbook follows that path:

1. Describe your resources in an inventory (*Build a GeoNode*).
2. Let the factory write the GeoCards and serve them (*Turn local resources into GeoCards*).
3. Check them automatically and prepare for review (*Automated evaluation and review*).
4. Announce the node to the registry (*Broadcast the node*).
5. Make it reachable and let callers in (*Connect to the Platform and GeoHarness*).

## Install the SDK

Install SDK v1.1.4 from GitHub into its own virtual environment, with the `server` and `mcp` extras if you will run a node. The SDK is not on PyPI for this release.

**Prerequisites:** Python 3.10 or later (3.12 recommended), `git`, and the libraries your own data and models need.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
# lightweight core: GeoCard schemas, validation, registration
pip install 'git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
# to run a node over HTTP and official MCP
pip install 'geonexus-sdk[server,mcp] @ git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
```

| Extra | Adds | You need it to |
| --- | --- | --- |
| *(none)* | Pydantic, JSON Schema, YAML | Write and validate GeoCards and inventories |
| `server` | FastAPI, Uvicorn, httpx, JWT | Serve a GeoNode over GeoMCP HTTP |
| `mcp` | Official MCP library | Serve the node as MCP tools |
| `http` | httpx | Call nodes from Python |
| `geo` | numpy, rasterio, shapely, pyproj | Run the built-in raster and vector skills |
| `all` | All of the above | Run the SDK demos |

The install adds these commands:

| Command | Purpose |
| --- | --- |
| `geonode-factory` | Scan a folder, generate cards, inspect readiness offline, serve a node |
| `geonode-admission` | Run the reference admission and rating service |
| `geonode-repair` | Turn a rating into remediation tasks |
| `georegister` | Import external metadata (STAC, OGC, OpenAPI, MCP) as card drafts and submit them |
| `geonode-ops`, `geonode-quota` | Owner-side operations: leases, quotas, usage |
| `geonexus` | General CLI: validate cards, run demos, run registries |

Check the install with the bundled demo. It starts two loopback nodes, runs a three-step chain across them and walks the full review path:

```sh
python examples/resource_node_demo.py --output /tmp/geonexus-demo   # from a clone of the repo
```

## Build a GeoNode that supplies compute and storage

A GeoNode is built from one file, the inventory. You declare the node and its resources there, the node factory turns them into cards, and one command serves them. The fastest start is to let the factory scan a data folder for you.

### Step 1: scan a folder into a draft node

```sh
geonode-factory init ./my-data \
  --node-id my-institute-node --name "My Institute Node" \
  --operator "My Institute" --endpoint http://127.0.0.1:9841 \
  --include-local-compute --output ./my-node
```

`init` finds `.geojson` and `.csv` files (at most 100, skipping symbolic links), adds a compute card for this machine, and writes three files to `./my-node` (which must not exist yet):

| File | What it is |
| --- | --- |
| `inventory.json` | The node and resource declarations you edit from now on |
| `readiness-gaps.json` | What is still missing: licence, release version, source |
| `README.md` | How to inspect and serve this node |

### Step 2: complete the node declaration

Open `inventory.json`. The `node` block identifies the node; the top-level fields set its limits.

| Field | Meaning | Default and limit |
| --- | --- | --- |
| `node.node_id` | Stable id: letters, digits, `.`, `_`, `-` | Required |
| `node.name`, `node.operator` | Display name and the responsible institution | Required |
| `node.endpoint` | The exact base URL clients will use | Required; see *Connect* |
| `node.protocol` | `geomcp-http` or `mcp-http` | `geomcp-http` |
| `node.jurisdictions` | Where the data may be processed, e.g. `["CN"]` | Empty |
| `node.capacity` | `cpu_cores`, `memory_gib`, `gpu_count` | Filled from the machine for CPU and memory; GPU stays unknown |
| `node.provider_class` | `third_party` or `official` | `third_party` |
| `revision` | Change counter for the whole node | 1; bump on every change |
| `resource_root` | The only folder the node may read files from | Required; must exist |
| `max_file_bytes` | Largest file served | 2 MB; at most 100 MB |
| `timeout_seconds` | Per-call time limit | 15 s; at most 300 s |
| `max_concurrency` | Calls run at the same time | 1; at most 64 |
| `allowed_http_endpoints` | Exact upstream URLs HTTP resources may call | Empty |

### Step 3: offer storage

Every CSV or GeoJSON file under `resource_root` that you list becomes a `data` card with a read tool. The node records each file's SHA-256 hash. If the file changes later, reads are refused until you rebuild and bump `revision`, so a reviewed snapshot can never change silently.

Files larger than 100 MB, rasters and data cubes do not fit this adapter. Serve them from a STAC or COG service and list them with the `catalog` adapter (described, not served) until a raster adapter is available.

### Step 4: offer compute

`--include-local-compute` adds a `compute` card (adapter `local-compute`). It reports this machine's CPU cores and memory; GPU count and free capacity stay *unknown* until someone verifies them independently. A compute card advertises capacity. It does not let callers run arbitrary code: compute is used through the skills and models you publish.

### Step 5: start the node

The node key is the password every caller must send. Keep it out of the inventory and out of git.

```sh
export GEONEXUS_NODE_API_KEY="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
geonode-factory serve ./my-node/inventory.json --port 9841                    # GeoMCP
geonode-factory serve ./my-node/inventory.json --protocol mcp --port 9842     # official MCP, separate process
curl http://127.0.0.1:9841/health                                             # no key needed
```

| Route | Method | Key |
| --- | --- | --- |
| `/health` | GET | Not needed |
| `/geomcp` | POST, JSON-RPC 2.0 | `X-API-Key` header |
| `/mcp` (MCP process) | POST, MCP Streamable HTTP | `X-API-Key` header |

The node binds `127.0.0.1` by default, so only this machine can reach it. *Connect to the Platform and GeoHarness* explains how to open it up safely.

### Step 6 (when you have code): embed the factory in Python

The `serve` command cannot load Python code from a config file, by design. If your node has Python skills or models, write a small start script that builds the inventory, registers the handlers and serves the app:

```python
import os, uvicorn
from geonexus.node_factory import FactoryNode, Inventory

inventory = Inventory.model_validate_json(open("my-node/inventory.json").read())
handlers = {"callable.skill.ndvi": ndvi_handler}      # see the next section
node = FactoryNode(inventory, api_key=os.environ["GEONEXUS_NODE_API_KEY"], handlers=handlers)
uvicorn.run(node.create_app(), host="127.0.0.1", port=9841)   # create_mcp_app() for MCP
```

## Turn local data, models, operators and agents into GeoCards

Each resource you list in the inventory becomes one GeoCard. You choose its `kind` (what it is) and its `adapter` (how the node reaches it); the factory writes the card, the JSON Schemas and the callable tool `resource.<resource_id>`.

| What you have | `kind` | `adapter` | What the node does |
| --- | --- | --- | --- |
| A CSV or GeoJSON file up to 100 MB | `data` | `csv`, `geojson` | Serves it through a read tool, pinned by SHA-256 |
| A large raster, a remote archive, a STAC collection | `data` | `catalog` | Describes it; not callable until it has a service |
| A Python function (an operator) | `skill` | `python` | Runs it in the node on the caller's input |
| A model that runs in Python | `model` | `python` | Runs it in the node |
| A model or operator behind an HTTP JSON service | `model`, `skill` | `http-json` | Forwards the call to an allowlisted URL |
| An AI agent | `skill` or `model` | `python` or `http-json` | Runs the agent as a tool (see below) |
| This machine's CPU and memory | `compute` | `local-compute` | Advertises capacity |
| A STAC Item, OGC Process, OpenAPI operation or MCP tool description | any | `catalog` first | Imports the metadata as a draft for you to check |

### Fields every resource needs

The SDK never guesses provenance. Anything you leave empty stays *unknown* and lowers the readiness rating.

| Field | What to put | Example |
| --- | --- | --- |
| `resource_id` | Stable id, unique in the node | `data.district-yields` |
| `name`, `description` | Plain words a stranger understands | `District maize yields 2001–2020` |
| `license` | An SPDX id or the terms of use | `CC-BY-4.0` |
| `version` | Your release identity, not a date you made up | `1.2.0`, a DOI version |
| `provider`, `source` | Who supplies it, and an `https://`, `doi:` or `urn:` reference | `doi:10.5281/zenodo.123` |
| `visibility` | `public`, `restricted`, `sensitive` or `secret` | `restricted` |
| `publication.stage` | `draft`, `experimental`, `stable` or `deprecated` | `experimental` |
| `metadata` | Extra GeoCard fields: `spatial`, `temporal`, `bands`, `tags` | See below |

`metadata` may not override identity, access, licence or provenance fields; use the explicit fields above for those.

### Data

```json
{
  "resource_id": "data.district-yields",
  "kind": "data", "adapter": "csv", "path": "yields/district_yields.csv",
  "name": "District maize yields 2001-2020",
  "description": "Annual maize yield (t/ha) per district, from national statistics",
  "license": "CC-BY-4.0", "version": "1.0.0",
  "provider": "My Institute", "source": "https://example.org/yields",
  "visibility": "restricted",
  "metadata": {
    "spatial": {"bbox": [97.3, 18.1, 135.1, 53.6], "crs": "EPSG:4326"},
    "temporal": {"start": "2001-01-01T00:00:00Z", "end": "2020-12-31T23:59:59Z", "interval": "P1Y"},
    "tags": ["agriculture", "yield"]
  }
}
```

CSV values come back as strings. Say what each column means and its unit in the description, or in a `columns` note in `metadata`.

### Operators and in-process models (Python)

`callable_resource` wraps an existing, type-annotated function. It builds the input schema from the signature and returns `{"result": <return value>}`.

```python
from geonexus.node_factory import callable_resource

def ndvi(red: list[float], nir: list[float]) -> list[float]:
    """Normalised difference vegetation index per pixel."""
    return [(n - r) / (n + r) if n + r else 0.0 for r, n in zip(red, nir)]

spec, handlers = callable_resource(
    ndvi, "skill.ndvi", kind="skill",
    license="Apache-2.0", version="1.0.0",
    provider="My Institute", source="https://github.com/my-institute/ndvi",
)
# add spec to inventory.resources; pass handlers to FactoryNode(..., handlers=handlers)
```

Supported annotations are `str`, `int`, `float`, `bool`, `dict`, `list`, `list[T]`, `dict[str, T]`, unions, `Literal` and `None`. For anything richer (arrays with units, enums with meaning, bounds), pass `input_schema=` and `output_schema=` yourself: both must be JSON Schema objects. To write a handler by hand, register `handler(params: dict, context) -> dict` under the name in the resource's `handler` field.

The node fingerprints the handler's code. If the code changes while the node runs, calls are refused until you rebuild and bump `revision`.

### Models behind an HTTP service

Keep the model where it already runs (a GPU server, a container) and let the node forward calls to it.

```json
{
  "allowed_http_endpoints": ["https://models.example.org/flood/v2/predict"],
  "resources": [{
    "resource_id": "model.flood-depth", "kind": "model", "adapter": "http-json",
    "endpoint": "https://models.example.org/flood/v2/predict",
    "credential_ref": "flood-upstream",
    "input_schema":  {"type": "object", "required": ["bbox"], "properties": {"bbox": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}}},
    "output_schema": {"type": "object", "required": ["max_depth_m"], "properties": {"max_depth_m": {"type": "number", "minimum": 0}}},
    "name": "Flood depth model v2", "description": "...", "license": "...", "version": "2.0.0"
  }]
}
```

The node POSTs the caller's JSON to that exact URL and checks the reply against `output_schema`. It follows no redirects, enforces the timeout and byte limit, and sends the upstream key as `X-API-Key`. The key itself is resolved at start-up: `FactoryNode(..., credentials=lambda ref: os.environ.get("UPSTREAM_KEY") if ref == "flood-upstream" else None)`. Never put it in the inventory.

### Agents

The v1.1.4 factory has no separate agent adapter. Publish an agent as a `skill` (it transforms the caller's input) or a `model` (it produces predictions or plans), with `python` if it runs in the node or `http-json` if it is a service. Three rules make an agent reviewable:

- Give it strict input and output schemas, so callers and probes know what a valid answer looks like.
- Name the underlying model and its version in `description` or `metadata`, and pin them.
- Provide a sample input whose output can be checked, because inspectors verify with samples.

An agent's `SKILL.md` or prompt file is guidance text, not a GeoCard skill, and it grants no permissions on the node.

### Existing metadata (STAC, OGC, OpenAPI, MCP)

If a resource is already described elsewhere, import that description instead of retyping it:

```sh
georegister inspect stac-item.json --kind data
georegister init process.json --kind operator --node http://127.0.0.1:9841 --out draft.json
```

In Python, `resource_from_metadata(kind, metadata)` returns a `catalog` ResourceSpec. Imports are drafts: confirm the endpoint, contract and licence, then switch the adapter to `http-json` to make the resource callable.

### Recipes: chain cards into a method

A recipe ties cards into a reusable workflow. Steps reference earlier outputs with `step://<step>/<output>` and recipe parameters with `${params.<name>}`.

```yaml
recipe_version: "1.0"
id: recipe://my-institute/flood-exposure@1.0.0
name: Flood exposure in an area
params:
  - {name: bbox, type: array, required: true, target: s1.params.bbox}
requires: [data.district-population, model.flood-depth]
steps:
  - {id: s1, kind: model, uses: model.flood-depth, params: {bbox: "${params.bbox}"}}
  - id: s2
    kind: skill
    uses: skill.exposed-population
    depends_on: [s1]
    inputs: {depth: step://s1/max_depth_m}
entrypoint: s1
```

### See the cards

Run `geonode-factory inspect inventory.json --output ./inspection`. Its `announcement.json` holds every card exactly as the node will publish it; a running node returns the same cards from `geo.describe`.

## Automated evaluation and review

Every node passes three gates before anyone can use it: an automatic rating, independent probes, and a human review. The first two are automated and you can run them yourself before you submit. Only the third approves anything.

| Gate | Who runs it | What it checks | Result |
| --- | --- | --- | --- |
| 1. Readiness rating | The SDK, offline | Declarations: licence, release, provenance, contracts, maturity | Grade A–D or `not_ready`, with blockers and fixes |
| 2. Independent probes | An inspector account that is not you | The live node: health, cards match the declaration, sample calls meet their contracts | Dated evidence per resource |
| 3. Human review | A Platform administrator | Everything above, plus judgment | Node and each resource approved or rejected separately |

### Gate 1: the readiness rating

```sh
geonode-factory inspect ./my-node/inventory.json --output ./inspection
```

This runs offline: no network calls, nothing executed, nothing approved. It writes `announcement.json` (the cards), `assessment.json` (the rating) and `remediation/` (a task list of what to fix).

Each resource is scored out of 100 on five dimensions. Missing evidence scores zero, so a sparse declaration cannot look good.

| Dimension | Weight | Full marks need |
| --- | --: | --- |
| Metadata completeness | 25 | Description, licence, provider, source, version; for data also CRS, extent, time and access |
| Provenance evidence | 20 | Independent verification of the source (a declared source alone scores 40 of 100) |
| Publication maturity | 15 | Stage `stable`, plus documentation and a reproducible example |
| Interface contract | 25 | Valid JSON Schema input and output, or a declared data access |
| Reproducibility evidence | 15 | An independent replay by an authenticated inspector |

Grades: **A** ≥ 85, **B** ≥ 70, **C** ≥ 50, otherwise **D**. A hard blocker makes the resource `not_ready` whatever its score. Under readiness-v2 the blockers include: no licence, no release version (auto-generated `snapshot-` versions do not count), no provider or source, an invalid execution schema, and (with `require_execution_verified`) no passing independent execution probe.

The node itself is scored on declaration completeness (20%), compute evidence (25%), reachability (25%) and the share of resources with complete contracts (30%). Scientific correctness is reported separately as pass, fail or unknown, and stays unknown until a domain reviewer checks it.

### Gate 2: independent probes

An inspector calls your running node with sample inputs you supply. For each resource the probe checks that the live card and schemas match the declaration and that the output meets its contract. You can rehearse this locally with the same classes the Platform uses:

```python
import httpx
from geonexus.admission import AdmissionService, Principal, RatingPolicy
from geonexus.geomcp import GeoMCPClient
from geonexus.node_factory.verification import NodeVerifier

owner = Principal(subject="node-provider", scopes={"nodes:submit"})
inspector = Principal(subject="rehearsal-inspector", scopes={"nodes:review", "observations:write"})
policy = RatingPolicy(version="readiness-v2", require_execution_verified=True,
                      trusted_issuers={inspector.subject})
service = AdmissionService("selfcheck.sqlite3", policy)
service.submit(node.announcement(), owner)        # node = your running FactoryNode

def client(n):
    return GeoMCPClient(n.endpoint, api_key=key,
                        client=httpx.Client(base_url=n.endpoint, timeout=120, trust_env=False))

samples = {"data.district-yields": {}, "skill.ndvi": {"red": [0.1], "nir": [0.5]}}
proof = NodeVerifier(service, inspector, client, max_probes=20).run(
    "my-institute-node", samples, authorized=True)
print(proof["health"]["outcome"], {r: p["passed"] for r, p in proof["probes"].items()})
```

Prepare one sample input for every callable resource; a resource without a sample stays *untested*. A passing probe proves the sample ran and met its contract, not that the method is scientifically right for every input. Probes are capped at 100 per run because HTTP models may cost money per call.

### Gate 3: human review

The Platform administrator sees the rating, the evidence and the raw declaration, then approves the node and each resource separately. The rules are fixed:

- You cannot approve your own node or resources, even if your account has reviewer rights.
- Approving the node does not approve its resources.
- A high grade never approves anything automatically, and a low grade does not reject anything automatically.
- A new `revision` voids old approvals and evidence; the new version is reviewed again.
- `restricted`, `sensitive` and `secret` resources stay non-public after approval.

### Fixing what the review finds

Work through the `remediation/` tasks, then repeat the gates:

1. Fill the missing fields in `inventory.json`, or fix the schema or handler.
2. Bump `revision`, rebuild, restart.
3. Run `geonode-factory inspect` again and compare.
4. Ask the inspector to re-probe; the reviewer closes each issue only against fresh evidence.

To draft a contract from real examples, `geonode-repair draft <snapshot> --tool <tool> --input-sample in.json --output-sample out.json --output draft.json` proposes a schema, and `geonode-repair check` validates samples against it. Both only read local files; nothing is changed or approved for you.

## Broadcast the node and its capabilities

Broadcasting means sending the registry a signed-off snapshot of your node, its NodeAnnouncement, and keeping it alive with renewals. The registry answers with a *pending* receipt; the node becomes discoverable only after the review in the previous section.

**What leaves your machine:** node identity, cards, schemas, versions, visibility and a digest of them all. **What never leaves:** data files, model weights, source code, and any key.

### Before you broadcast

- [ ] `node.endpoint` is the address the Platform and GeoHarness will actually call (see the next section).
- [ ] Every resource has `license`, `version`, `provider` and `source`, or you accept a `not_ready` rating for it.
- [ ] `visibility` and `publication.stage` are set on purpose for each resource.
- [ ] Gate 1 shows no blocker you can fix yourself, and your local probe rehearsal passes.
- [ ] You have a registry URL and a submit key from the Platform administrator.

### Announce

From the program that runs the node (the key comes from your secret store, never from a file in the repo):

```python
announcement = node.announcement(ttl_seconds=3600)          # lease of one hour
receipt = node.node.announce(registry_url, announcement, api_key=registry_key)
print(receipt)                                                # pending: not a launch permit
```

Or from the command line, using the `announcement.json` that `geonode-factory inspect` wrote (make it fresh, because its lease starts when it is written):

```sh
export GEONEXUS_ADMISSION_API_KEY=<submit key from the Platform>
geonode-admission submit ./inspection/announcement.json --registry <registry URL>
```

### Keep the lease alive

An announcement expires at the end of its lease, and an expired node drops out of the catalogue and out of planning. Re-send the same announcement, with the same `revision`, before it expires: only the timestamps change, so approvals stay valid. The SDK starts no background thread for this, so schedule it yourself (cron, systemd timer or launchd), for example every 30 minutes for a one-hour lease.

### Change, pause or withdraw

| You want to | Do this | Effect |
| --- | --- | --- |
| Change a card, binding, file or version | Bump `revision`, rebuild, restart, announce | Old approvals and evidence no longer apply; the new revision is reviewed |
| Pause for maintenance | Stop renewing | The lease lapses and the node leaves planning; renew to return with approvals intact |
| Withdraw for good | Stop renewing and ask the administrator to withdraw it | A withdrawal record propagates to subscribed registries |

Changing content without bumping `revision` is rejected, so a reviewed node cannot change silently.

### Registering single cards instead of a node

To list one resource that is served elsewhere (for example an existing OGC service), submit a card draft to the card registry:

```sh
export GEONEXUS_REGISTRY_API_KEY=<submit key>
georegister validate draft.json
georegister probe draft.json          # checks reachability only
georegister submit draft.json --registry <registry URL>
```

The submission always starts as *pending*, whatever the draft says about itself.

## Connect to the Platform and GeoHarness

The Platform and GeoHarness reach a node in one way: an HTTP POST to `<endpoint>/geomcp` with the node key in the `X-API-Key` header. Connecting therefore comes down to three things: an address they can reach, that same address in `node.endpoint`, and the key in their hands.

### Rule 1: the endpoint must be the real address

Every card embeds `<node.endpoint>/geomcp` as its access URL, and probes compare the address they called with the one the node declares. If the node declares `http://127.0.0.1:9841` but GeoHarness calls `http://10.0.0.5:9841`, verification fails. Whenever the address changes, update `node.endpoint`, bump `revision`, rebuild and re-announce.

### Rule 2: choose how the node is reachable

| Where the caller is | Use | `node.endpoint` example | Start the node with |
| --- | --- | --- | --- |
| The same computer (testing) | Loopback | `http://127.0.0.1:9841` | `--host 127.0.0.1` (default) |
| The same office or home network | The machine's LAN address | `http://192.168.1.20:9841` | `--host 192.168.1.20` |
| Any network, private (recommended for remote GeoHarness) | A private overlay network: Tailscale, WireGuard or a company VPN | `http://100.64.10.20:9841` | `--host 100.64.10.20` |
| The public internet | HTTPS behind a reverse proxy with TLS and an identity gateway | `https://node.my-institute.org` | `--host 127.0.0.1`, the proxy forwards to it |
| Production for the team | The team's container cluster deployment | The cluster's service URL | Per the deployment manifests |

Bind to the one interface you mean, not `0.0.0.0`, unless a firewall stands in front: the key protects every call except `/health`, but fewer open doors is better. Plain HTTP is acceptable only on loopback, a trusted LAN or an encrypted overlay network.

### Worked example: a laptop node reachable by a remote GeoHarness

Both machines sign in to the same private overlay network (Tailscale in this example), which gives the node machine a stable private address such as `100.64.10.20`.

1. On the node machine, set `"endpoint": "http://100.64.10.20:9841"`, bump `revision` and rebuild.
2. Keep the key outside the project, readable only by you:

   ```sh
   mkdir -p ~/.config/geonexus && chmod 700 ~/.config/geonexus
   (umask 077; python -c 'import secrets;print(secrets.token_urlsafe(32))' > ~/.config/geonexus/my-node.key)
   ```
3. Start the node on that address only:

   ```sh
   GEONEXUS_NODE_API_KEY="$(cat ~/.config/geonexus/my-node.key)" \
     geonode-factory serve ./my-node/inventory.json --host 100.64.10.20 --port 9841
   ```
4. From the GeoHarness machine, check it:

   ```sh
   curl http://100.64.10.20:9841/health                       # expect {"status":"ok", ...}
   curl -s -X POST http://100.64.10.20:9841/geomcp \
     -H "X-API-Key: <node key>" -H 'content-type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"geo.capabilities","params":{}}'
   ```

   A 401 means the key is wrong or missing; a timeout means the address or firewall is wrong.
5. In GeoHarness, add the node as a native GeoMCP source with URL `http://100.64.10.20:9841/geomcp` and the node key as its credential. GeoHarness keeps that key in the account's private workspace and sends it as `X-API-Key`.

To keep the node running after you log out or reboot, run step 3 under a service manager (launchd on macOS, systemd on Linux) instead of a terminal.

### Connecting through the Platform

For a node that others should find, the Platform is the front door:

1. Announce the node to the Platform's registry (previous section).
2. An administrator reviews it; independent probes call your endpoint, so it must be reachable from the Platform's probe host.
3. Once the node and its resources are approved, they appear in the shared GeoCard catalogue. The Platform workbench and GeoHarness both plan from that catalogue.
4. Every call is checked again at run time: approval, current revision, lease, the user's access, budget, sovereignty and the task contract. Unknown is never treated as allowed.
5. Usage counts against the node's own quotas. A native GeoMCP node reports them; an MCP-only node shows *unsupported*.

### Calling a node yourself

| Method | Purpose | Example `params` |
| --- | --- | --- |
| `geo.health` | Is it up? | `{}` |
| `geo.capabilities` | Which tools and cards does it offer? | `{}` |
| `geo.describe` | Full cards and schemas | `{"geocards": ["data.district-yields"]}` |
| `geo.execute` | Run a tool | `{"skill": "resource.skill.ndvi", "params": {"red": [0.1], "nir": [0.5]}}` |

Errors arrive as JSON-RPC errors (for example 2002, card not found; 2004, invalid argument), never as a successful result with a bad status. MCP clients use the separate MCP process at `<host>:<mcp port>/mcp`, which offers the tools `geo_capabilities`, `geo_describe`, `geo_execute`, `geo_invoke`, `geo_plan` and `geo_health` with the same `X-API-Key` header.

## Security and operations checklist

Go through this list before a node leaves your own machine, and again after every change of address or revision.

**Keys**

- [ ] The node key is random (at least 32 characters) and lives in an environment variable or secret store, never in the inventory, a card or git.
- [ ] Each upstream HTTP service has its own key, referenced by `credential_ref` and resolved at start-up.
- [ ] You know how to rotate the key: change it, restart the node, update GeoHarness and the Platform.

**Network**

- [ ] The node binds one specific address, not `0.0.0.0`, unless a firewall is in front.
- [ ] Traffic leaving a trusted network is encrypted: an overlay network, or HTTPS behind a reverse proxy with an identity gateway.
- [ ] `allowed_http_endpoints` lists exact upstream URLs only.

**What the node exposes**

- [ ] `resource_root` is a narrow folder holding only what you mean to share.
- [ ] Each resource's `visibility` is deliberate; the default `restricted` requires the key even for reading cards.
- [ ] Limits fit the hardware: `max_file_bytes`, `timeout_seconds`, `max_concurrency`.
- [ ] For several tenants, a node policy (`geonode-factory serve --node-policy node-policy.json`) sets per-tenant credentials and quotas.

**Code**

- [ ] Python handlers are your own reviewed code. The node does not sandbox them, so run untrusted or heavy code in a container or behind an HTTP service.
- [ ] Dependencies and model versions are pinned, because the code fingerprint does not cover installed packages.

**Running it**

- [ ] The node runs under a service manager (launchd, systemd or the cluster), with logs kept.
- [ ] Something renews the announcement lease and watches `GET /health`.
- [ ] Every change bumps `revision`, is rebuilt, inspected and re-announced.

## Troubleshooting

Most problems show up as one exact message. Find yours in the left column.

| Message or symptom | Cause | Fix |
| --- | --- | --- |
| `Set an execution key` | `serve` started without a node key | `export GEONEXUS_NODE_API_KEY=...` in the same shell |
| HTTP 401 on everything except `/health` | Key missing or wrong in the request | Send `X-API-Key: <node key>`; restricted nodes need it even for `geo.describe` |
| Timeout or "connection refused" from another machine | Node bound to `127.0.0.1`, wrong address, or a firewall | Start with `--host <reachable address>`; test `/health` from the caller's machine |
| Probe fails although calls work by hand | `node.endpoint` differs from the URL the caller used | Make them identical, bump `revision`, rebuild |
| `Data changed; rebuild and re-review the new snapshot` | A served file changed after the node started | Bump `revision`, rebuild, restart, re-announce |
| `Handler code changed; rebuild and re-review` | Handler code changed while running | Same as above |
| `Handler is not registered by the trusted embedding application` | A `python` resource served with the plain `serve` command, or a handler name typo | Start from your own script with `FactoryNode(..., handlers=...)` |
| `Adapter does not implement this resource kind` | Wrong `kind` and `adapter` pair | Use the table in *Turn local resources into GeoCards* |
| `HTTP execution endpoint is not explicitly allowlisted` | `endpoint` missing from `allowed_http_endpoints` | Add the exact URL |
| `Runnable resources require object input and output contracts` | A schema whose top-level `type` is not `object` | Wrap values in an object, e.g. `{"result": ...}` |
| `Unsupported annotation; supply an explicit schema` | `callable_resource` cannot translate a type hint | Pass `input_schema=` and `output_schema=` |
| `Instance violates declared execution contract` | Input or output did not match its schema | Fix the request, or the handler, or the schema |
| `Endpoint fragments are not supported.` | A URL in `source` or `endpoint` contains `#...` | Remove the fragment |
| `Put credentials in a credential reference, not the endpoint.` | A key or password inside a URL | Use `credential_ref` |
| `Data exceeds configured byte budget` | File larger than `max_file_bytes` | Raise the limit (at most 100 MB) or serve it via STAC/COG |
| `Node concurrency budget exhausted` | More simultaneous calls than `max_concurrency` | Raise the limit or retry later |
| `Announcement TTL must be 60..86400 seconds` | Lease shorter than 1 minute or longer than 24 hours | Choose a TTL in range |
| Every resource is `not_ready` | Licence, release version or source missing | Expected until you fill them; see `readiness-gaps.json` |
