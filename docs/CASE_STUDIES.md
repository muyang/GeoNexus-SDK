# GeoNexus SDK v1.1.4 — Developer Case Studies

*SDK v1.1.4 · 2026-12-11 · code in [`examples/case_studies/`](../examples/case_studies/) · see also the [Handbook](HANDBOOK.md)*

## Introduction

Sixteen runnable case studies take a developer from one GeoCard to a reviewed node that GeoHarness can plan with. Every case runs against GeoNexus SDK v1.1.4. The code and data are in `examples/case_studies/` of the GeoNexus-SDK repository, and each case ends with the output you should see.

The cases follow one thread so that results build on each other: East Africa's October–December "short rains", the El Niño–Southern Oscillation (ENSO) that drives them, maize yields, and population in Nairobi. The data are small extracts of public products served by GGPGNode, with licences listed in `data/SOURCES.md`.

**Who this is for:** Python developers who want to publish data, operators, models or agents on a GeoNexus node, and teams that run GGPGNode or GeoHarness. You need Python 3.10 or later (3.12 recommended) and a terminal; no GIS desktop software is required.

**How to read it:** Parts A and B are short and teach one SDK feature each. Part C works with time: one season in one year, then 44 and 76-year series. Part D adds review, broadcast, MCP, a two-node workflow and GeoHarness. Case 11 needs a running GGPGNode, and case 16 needs GeoHarness only for its last step; every other case runs offline.

| # | Case | Input → output | Time span | Main SDK features |
| --- | --- | --- | --- | --- |
| 1 | Describe a dataset as a GeoCard | GeoJSON file → GeoCard JSON | — | `GeoCardBuilder`, schema validation |
| 2 | Turn a data folder into a node | CSV, GeoJSON → GeoMCP JSON-RPC | 2020 | `geonode-factory init`, `inspect`, `serve`; `GeoMCPClient`; error codes |
| 3 | Publish a Python function as an operator | JSON arrays → JSON arrays | — | `callable_resource`, `FactoryNode`, code fingerprint |
| 4 | Population per sub-county from a raster | GeoTIFF + GeoJSON → table | 2020 | Python skill with explicit schemas, `geo` extra |
| 5 | Hospitals per sub-county | GeoJSON in the request → GeoJSON | 2020 | Vector in and out, input schema for GeoJSON |
| 6 | A rainfall outlook model, in process and behind HTTP | JSON → JSON | trained on 1981–2024 | `model` kind, `python` and `http-json` adapters, `credential_ref`, contract bounds |
| 7 | An analyst agent that writes Markdown | JSON → Markdown | any | Agent published as a skill, pinned version, sample input |
| 8 | One season: the 2023 short rains | CSV → JSON | 2023 | Temporal metadata, bounded parameters |
| 9 | Four decades of rainfall: anomalies and trend | CSV → CSV and JSON | 1981–2024, monthly | Long series, tabular results inline |
| 10 | Niño 3.4 from NetCDF, and its link to rainfall | NetCDF → CSV | 1950–2025, monthly | Data card with interval, chained operators |
| 11 | Pull long series from GGPG public products | GeoMCP → CSV | 2000–2020 yearly; 1981–2024 monthly | `GeoMCPClient` against GGPGNode, spatial and temporal context |
| 12 | From `not_ready` to a grade: rate, repair, re-rate | Inventory → assessment | — | readiness-v2, `geonode-repair` |
| 13 | Probe, review and announce | Live node → evidence, approvals, receipt | — | `NodeVerifier`, `AdmissionService`, leases, revisions |
| 14 | Let an AI assistant call the node over MCP | MCP tools | — | `create_mcp_app`, MCP client |
| 15 | A two-node workflow: ENSO → rainfall outlook → brief | Recipe YAML → outlook, brief, manifest | 2023 and 2025 | Recipes, `materialize()`, `GovernedExecutor` |
| 16 | Add your node to GeoHarness as a peer | Node → GeoHarness catalogue | — | GH\_PEERS, node keys, peer check |

## GeoNexus SDK v1.1.4 at a glance

The SDK turns files, functions and services you already have into a GeoNode: a small server that describes each resource as a GeoCard and runs requests over GeoMCP (JSON-RPC 2.0 at `POST /geomcp`). The data and code never leave your machine. Callers receive the cards and the results.

| Feature | What it gives you | Python entry point or command | Cases |
| --- | --- | --- | --- |
| GeoCard | A machine-readable identity card: type, extent, time, licence, provenance, access, contracts | `geonexus.geocard.GeoCardBuilder`, `validate_card_schema` | 1 |
| Contract check | Decides before anything runs whether a card covers a request (CRS, bbox, period, bands, resolution) | `ContractValidator().check(card, bbox=..., crs=...)` | 1 |
| Inventory and node factory | One file lists what a node offers; the factory writes the cards, schemas and tools | `geonode-factory init / inspect / serve`; `FactoryNode`, `Inventory`, `ResourceSpec` | 2–7 |
| Adapters | `csv`, `geojson` (files pinned by SHA-256), `python` (in-process functions), `http-json` (allowlisted services), `local-compute`, `catalog` (described only) | `ResourceSpec(adapter=...)` | 2–6, 10 |
| Operators from functions | A typed Python function becomes a tool with input and output JSON Schemas | `callable_resource(func, id, kind=...)` | 3, 10 |
| GeoMCP | `geo.capabilities`, `geo.describe`, `geo.execute`, `geo.invoke`, `geo.plan`, `geo.health`; key in `X-API-Key` | `geonexus.geomcp.GeoMCPClient` | all |
| MCP adapter | The same tools for ordinary AI assistants over MCP Streamable HTTP | `FactoryNode.create_mcp_app()`, `serve --protocol mcp` | 14 |
| Readiness rating | readiness-v2 grades A–D or `not_ready`, with blockers and fixes | `geonode-factory inspect`, `geonode-repair` | 12 |
| Verification and admission | Independent probes with sample inputs; separate approvals for the node and each resource | `NodeVerifier`, `AdmissionService`, `Principal`, `RatingPolicy` | 13 |
| Announcement and lease | A dated snapshot of the node's cards, renewed before it expires; a new revision voids old approvals | `FactoryNode.announcement()`, `geonode-admission submit` | 13 |
| Recipes | A versioned, parameterised chain of cards; `materialize()` makes the run plan and `GovernedExecutor` runs it on approved nodes | `recipe://<namespace>/<name>@<semver>` | 15 |

**What the SDK does not do for you:** it never guesses a licence, release or source, never approves anything because a score is high, and never sandboxes your Python code. These are the owner's and the reviewer's decisions, and the cases show where each one is made.

**GGPGNode** is a GeoNexus node built on SDK v1.1.4 that serves 43 open global datasets clipped on request: population (WorldPop, 2000–2020), elevation, land cover, CHIRPS rainfall (1981 onwards), ERSST sea-surface temperature, FAOSTAT crops, World Bank indicators, boundaries, OpenStreetMap features and satellite imagery composites. Its tools are `layer.get`, `place.find` and the catalogue skills. Cases 10 and 11 use its products, and every bundled extract was made through it.

**GeoHarness** is the platform that plans and runs geospatial tasks across nodes. It imports the cards of peer nodes such as GGPGNode, reads each peer's key from GH\_NODE\_KEY\_\<ID> or \~/.config/geonexus/\<id>.key, and calls the nodes over GeoMCP. Case 16 adds your node next to GGPGNode.

## Setup

One virtual environment runs every case. Install SDK v1.1.4 from GitHub with the `server`, `mcp` and `geo` extras; the SDK is not on PyPI for this release.

```sh
git clone https://github.com/muyang/GeoNexus-SDK.git
cd GeoNexus-SDK/examples/case_studies
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt     # geonexus-sdk[server,mcp,geo] @ git+...@v1.1.4
python run_all.py                   # runs the offline cases and checks their results
```

**Layout.** Each case is one folder with a `run.py`; case 2 has a `run.sh` instead. Results go to that folder's `out/`, and the node's own log, including tracebacks of refused calls, goes to `logs/node.log`.

| Path | Holds |
| --- | --- |
| `common.py` | Study areas, key handling, `factory_node()` and `serve()` to run a node in a background thread |
| `geo_ops.py` | Area, cell coverage and zonal sums used by cases 4 and 5 |
| `data/` | The bundled extracts, `SOURCES.md` and `build_data.py`, which rebuilds them from GGPGNode |
| `c01_first_geocard/` … `c16_geoharness_peer/` | One folder per case |
| `run_all.py` | Runs the offline cases in order and checks each one's key result |

**Conventions used by every case:**

- **Keys.** A case node takes its key from `GEONEXUS_NODE_API_KEY` or makes a random one in memory; no key is ever written to a file. Keys for other nodes come from `GEONEXUS_KEY_<NAME>` or `~/.config/geonexus/<name>.key` (mode 600), the same place GeoHarness reads them.
- **Addresses.** Case nodes bind `127.0.0.1` on a free port, so nothing is exposed. Case 2 uses port 9841; set `PORT` to change it.
- **Proxies.** Clients are built with `trust_env=False`, so proxy variables do not redirect loopback or private-network calls.
- **Results are inline.** A factory node returns results in the JSON-RPC reply and does not serve files, so CSV and GeoJSON outputs travel inside the result and the client writes them to disk.

**Bundled data.** All files are small extracts made through GGPGNode on 2026-12-11. Licences are repeated in `data/SOURCES.md`; keep the attributions when you reuse them.

| File | Contents | Period | Source, licence |
| --- | --- | --- | --- |
| `kenya_counties.geojson` | 47 county polygons, simplified to 0.01° | — | geoBoundaries gbOpen ADM1, public domain |
| `kenya_county_population_2020.csv` | People per county (zonal sums) | 2020 | WorldPop 1 km UN-adjusted, CC BY 4.0 |
| `nairobi_subcounties.geojson` | 17 Nairobi constituencies | — | geoBoundaries gbOpen ADM2, CC BY 3.0 IGO |
| `nairobi_hospitals.geojson` | 284 points tagged `amenity=hospital` | retrieved 2026-12-11 | OpenStreetMap, ODbL 1.0 |
| `nairobi_worldpop_2020.tif` | 55 × 35 cells of about 1 km | 2020 | WorldPop, CC BY 4.0 |
| `nairobi_population_2000_2020.csv` | WorldPop total in Nairobi's bounding box | 2000–2020, yearly | WorldPop, CC BY 4.0 |
| `chirps_eastern_kenya_monthly_1981_2024.csv` | Area-mean rainfall, 37.5–40.5°E, 3.5°S–0.5°N | 1981–2024, monthly | CHIRPS v3.0, CC0 |
| `nino34_ersst_v5_1950_2025.csv` | Niño 3.4 SST, anomaly and ONI | 1950–2025, monthly | NOAA ERSST v5, public domain |
| `maize_east_africa_1990_2023.csv` | Maize production, area and yield for Kenya, Tanzania, Uganda, Ethiopia | 1990–2023, yearly | FAOSTAT QCL, CC BY 4.0 |

## Part A — Foundations

Three short cases cover the core loop: describe a resource, serve it, call it. After them you can publish any CSV, GeoJSON or Python function.

### Case 1 — Describe a dataset as a GeoCard

A GeoCard built from facts read out of the file validates against the official schema and can answer "does this cover my request?" before anything runs.

**Input:** `data/kenya_counties.geojson` · **Output:** `c01_first_geocard/out/kenya_counties.geocard.json` · **Run:** `python c01_first_geocard/run.py`

1. Compute the extent from the coordinates instead of typing it, so the card cannot drift from the data.
2. Fill one section per builder call:

   ```python
   card = (
       GeoCardBuilder(id="data.kenya-counties", type="data", name="Kenya counties (47, ADM1)",
                      description="47 county boundaries of Kenya, simplified to 0.01 degrees, ...")
       .spatial(bbox=bbox, crs="EPSG:4326", geometry="polygon")
       .provenance(provider="geoBoundaries (William & Mary geoLab)", source="https://www.geoboundaries.org",
                   lineage="gbOpen ADM1 for KEN, served by GGPGNode, simplified with shapely (0.01 deg)")
       .license(name="Public Domain", url="https://www.geoboundaries.org")
       .access(protocol="file", format="application/geo+json")
       .tag("kenya", "admin-boundaries", "adm1")
       .build()
   )
   report = validate_card_schema(card.to_dict())
   ```
3. Check three requests with `ContractValidator().check(card, bbox=..., crs=...)`.

Expected output:

```text
schema valid: True []
Nairobi, WGS 84          satisfied=True  reasons=['CRS compatible: ...', 'Spatial overlap: card bbox intersects requested bbox.']
Lima, Peru               satisfied=False reasons=[..., 'Spatial mismatch: card bbox does not intersect requested bbox.']
Nairobi, Web Mercator    satisfied=False reasons=['CRS incompatible: card declares EPSG:4326, request is EPSG:3857.', ...]
                         warnings=['Card bbox reprojected from EPSG:4326 to EPSG:3857 for comparison.']
```

- The Web Mercator request overlaps the card once reprojected, yet it fails: the check requires the request's CRS to match the card's. Clients should reproject the request rather than expect the node to.
- `validate_card_schema` never raises. Test `report.valid` and print `report.errors`.

### Case 2 — Turn a data folder into a node

Three commands turn a GeoJSON and a CSV into a running node with two read tools, and the node refuses every call without its key.

**Input:** Kenya's 47 counties (GeoJSON) and their 2020 population (CSV) · **Output:** a node on `http://127.0.0.1:9841` · **Run:** `bash c02_folder_to_node/run.sh`

1. Scan the folder: `geonode-factory init out/kenya-2020 --node-id ke-admin-2020 --name "Kenya counties 2020" --operator "GeoNexus case studies" --endpoint http://127.0.0.1:9841 --include-local-compute --output out/node`. The scanner finds both files, adds a compute card, and reports nine gaps: `license_required`, `provider_release_required` and `provenance_required` for each of the three resources.
2. Complete what only you know. `complete_inventory.py` sets each resource's id, licence, release, provider, source, extent, period and `visibility: public`. The untouched draft is kept as `out/inventory.draft.json` for case 12.
3. Serve it with a random key held only in the shell: `geonode-factory serve out/node/inventory.json --port 9841`.
4. Call it with curl (`/health`, then `geo.capabilities` with and without the key) and with Python (`call.py`):

   ```python
   with client(endpoint, key) as c:
       card = c.describe(geocards=["data.kenya-county-population-2020"])["geocards"][0]
       table = c.execute("resource.data.kenya-county-population-2020")["outputs"]
       rows = table["data"]["rows"]                  # CSV values arrive as strings
   ```

Expected output:

```text
{"status":"ok","node":"Kenya counties 2020","protocol":"geomcp","version":"1.0.0",...}
geo.capabilities without a key: HTTP 401
tools: ['resource.data.kenya-counties', 'resource.data.kenya-county-population-2020']
card: data.kenya-county-population-2020 | licence: CC-BY-4.0 | columns: ['county', 'population_2020']
rows: 47 | sha256: 5f8fd19ba173 | largest: [('Nairobi', 4631947), ('Mandera', 2656867), ('Nakuru', 2314181)]
Kenya total 2020: 53,294,149
unknown tool: code 2001: Skill not found: resource.data.no-such-thing
unexpected argument: code 2003: Skill 'resource.data.kenya-counties' failed: Instance violates declared execution contract
wrong key: Invalid JSON-RPC response envelope (status=401)
```

- The compute card gets no tool: it advertises capacity and runs nothing.
- Every read returns the file's SHA-256. If the file changes while the node runs, reads fail with `Data changed; rebuild and re-review the new snapshot`.
- A wrong key is refused before JSON-RPC, so `GeoMCPClient` reports it as an envelope error with `status=401`. Handle it apart from codes 2001 (no such tool) and 2003 (the call failed, here on its contract).
- WorldPop counts are modelled, and the GGPG card warns that county totals can differ markedly from census counts. Check outliers such as Mandera against the census before you use county figures.

### Case 3 — Publish a Python function as an operator

A typed function becomes a remote tool with JSON Schemas generated from its signature, and the node stops serving it if its code changes.

**Input:** a JSON array of ONI values (°C) · **Output:** a JSON array of ENSO phases · **Run:** `python c03_function_operator/run.py`

```python
def enso_phase(oni: list[float], threshold: float = 0.5) -> list[str]:
    """ENSO phase per 3-month ONI value (deg C): El Nino at or above +threshold, La Nina at or below -threshold."""
    return ["El Nino" if v >= threshold else "La Nina" if v <= -threshold else "neutral" for v in oni]

spec, handlers = callable_resource(enso_phase, "skill.enso-phase", kind="skill",
    license="Apache-2.0", version="1.0.0", provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK", visibility="public")
node = factory_node("enso-operators", "ENSO operators", [spec], handlers, port=port)   # FactoryNode(Inventory(...))
```

Expected output (the October–December ONI values come from case 10's index):

```text
input schema : {'type': 'object', 'properties': {'oni': {'type': 'array', 'items': {'type': 'number'}},
                'threshold': {'type': 'number'}}, 'required': ['oni'], 'additionalProperties': False}
output schema: {'type': 'object', 'required': ['result'], 'properties': {'result': {'type': 'array', 'items': {'type': 'string'}}}, ...}
  OND 2015: +2.57  El Nino
  OND 2016: -0.66  La Nina
  ...
  OND 2023: +1.92  El Nino
  OND 2024: -0.36  neutral
  OND 2025: -0.62  La Nina
bad input   : [2003] Skill 'resource.skill.enso-phase' failed: Instance violates declared execution contract
code changed: [2003] Skill 'resource.skill.enso-phase' failed: Resource execution failed; inspect private node logs
```

- `callable_resource` wraps the return value as `{"result": ...}` and makes every parameter without a default required.
- Units and meaning are not in a type hint. Put them in the docstring, which becomes the card's description, or pass `input_schema=` with bounds as case 6 does.
- The last call fails because the script replaced the function's code while the node ran. A changed handler needs a new `revision`, a rebuild and a new review.

## Part B — Formats and models

Four cases move beyond files read whole. They cover a raster, GeoJSON sent by the caller, a trained model in two deployments and an agent that writes Markdown. Each uses a `python` or `http-json` resource with hand-written schemas, because units, bounds and enumerations are what make a remote call safe.

### Case 4 — Population per sub-county from a raster

A Python skill sums a 2020 population raster inside 17 polygons and returns the table as JSON rows and as CSV text.

**Input:** `nairobi_worldpop_2020.tif` (55 × 35 cells of about 1 km) and `nairobi_subcounties.geojson` · **Output:** JSON rows and `out/nairobi_subcounty_population_2020.csv` · **Run:** `python c04_raster_zonal/run.py`

The node publishes three resources:

| Resource | Adapter | Why |
| --- | --- | --- |
| `data.nairobi-subcounties` | `geojson` | A vector file the node can serve whole, pinned by SHA-256 |
| `data.nairobi-worldpop-2020` | `catalog` | A raster is described (extent, period, band, unit) but not served as a file |
| `skill.subcounty-population` | `python` | The operator that reads both and returns numbers |

The skill's schemas carry the domain rules: `subcounties` must be names from the node's own list (`enum`), `format` is `json` or `csv`, and every output row has a non-negative integer `population` and a positive `area_km2`. The handler weights each cell by the share of it inside the polygon (a 10 × 10 supersample in `geo_ops.coverage`), so small sub-counties are not lost on a 1 km grid.

Expected output:

```text
17 sub-counties, total 4,679,490 people in 2020
  Mathare            217,563     2.87 km2  75,684/km2
  Embakasi North     258,889     5.35 km2  48,410/km2
  Kamukunji          342,722     8.82 km2  38,852/km2
  Kasarani           347,673   136.18 km2   2,553/km2
  Langata            356,375   209.92 km2   1,698/km2
two only: [('Kibra', 220060), ('Westlands', 250815)]
not a Nairobi sub-county: [2003] Skill 'resource.skill.subcounty-population' failed: Instance violates declared execution contract
```

- The total, 4.68 million, is within 1% of Nairobi's figure in case 2 (4.63 million), which was summed from a Kenya-wide raster with a whole-cell rule. Differences of this size come from the method, not the data.
- `"Mombasa"` is refused by the schema before the handler runs, so the handler never has to defend itself against names it does not know.

### Case 5 — Hospitals per sub-county: GeoJSON in, GeoJSON out

The caller sends its own points, the node joins them to its polygons and population, and a choropleth-ready FeatureCollection comes back. The caller's data is used for the call and never stored.

**Input:** a FeatureCollection of 284 OpenStreetMap hospitals in the request · **Output:** 17 sub-county polygons with `hospitals`, `population_2020` and `people_per_hospitals`, saved as `out/hospitals_per_subcounty.geojson` · **Run:** `python c05_vector_join/run.py`

The input schema states what a valid request is: a `FeatureCollection` of at most 5,000 `Point` features whose coordinates lie within ±180° and ±90°. The output is wrapped as `{"geojson": ..., "outside": n}`, because a runnable resource must return an object.

Expected output:

```text
sent 284 points; 17 polygons back; 0 outside
  Embakasi Central hospitals   2  people/hospital  122018
  Roysambu         hospitals   3  people/hospital   77119
  Embakasi West    hospitals   4  people/hospital   73350
  Embakasi South   hospitals  38  people/hospital    6417
  Kibra            hospitals  57  people/hospital    3861
projected coordinates: [2003] Skill 'resource.skill.points-per-subcounty' failed: Instance violates declared execution contract
```

- A point in metres (EPSG:3857) is refused by the coordinate bounds, which catches the most common GeoJSON mistake: coordinates that are not longitude and latitude.
- `amenity=hospital` in OpenStreetMap also covers clinics in some areas, which is why Kibra counts 57. The count measures mapping as much as provision; say so wherever you show it.

### Case 6 — A trained model, in process and behind HTTP

One short-rains outlook model is published twice: as a `python` resource running inside the node, and as an `http-json` resource forwarding to the service where the model already runs. Both return the same answer under the same contract.

**Input:** `{"oni_jas": <°C>}` · **Output:** expected October–December rainfall (mm), an 80% interval, percent of normal and tercile probabilities · **Run:** `python c06_outlook_model/train.py`, then `python c06_outlook_model/run.py`

`train.py` fits OND rainfall over semi-arid eastern Kenya (case 9's series) on the July–September ONI (case 10's index) for 1981–2024 and writes `model.json`:

```text
OND = 334.32 + 90.3 × ONI(JAS) mm;  residual SD 129.5 mm;  normal 1991–2020: 324.6 mm
r in sample 0.471;  r leave-one-out 0.341;  RMSE leave-one-out 137.9 mm
```

The HTTP deployment needs three things in the inventory and one at start-up:

```python
ResourceSpec(resource_id="model.outlook-http", kind="model", adapter="http-json",
             endpoint="http://127.0.0.1:<port>/predict", credential_ref="outlook-upstream",
             input_schema=INPUT, output_schema=OUTPUT, ...)
# inventory: allowed_http_endpoints=["http://127.0.0.1:<port>/predict"], timeout_seconds=10
FactoryNode(inventory, api_key=..., credentials=lambda ref: os.environ.get("OUTLOOK_UPSTREAM_KEY")
            if ref == "outlook-upstream" else None)
```

Expected output:

```text
refused at build time: HTTP execution endpoint is not explicitly allowlisted
OND 1997: ONI(JAS) +1.85 -> 501.4 mm [335.4, 667.3], 154% of normal, P(above) 0.92; observed 804 mm
OND 2010: ONI(JAS) -1.35 -> 212.4 mm [46.4, 378.4], 65% of normal, P(above) 0.2; observed 186 mm
OND 2023: ONI(JAS) +1.32 -> 453.5 mm [287.5, 619.5], 140% of normal, P(above) 0.84; observed 673 mm
OND 2025: ONI(JAS) -0.33 -> 304.5 mm [138.6, 470.5], 94% of normal, P(above) 0.44; not yet in the bundled series
ONI 7 C: [2003] Skill 'resource.model.outlook-inproc' failed: Instance violates declared execution contract
upstream refuses the old key: [2003] Skill 'resource.model.outlook-http' failed: Resource execution failed; inspect private node logs
```

- The script asserts that both deployments return identical JSON for every year, so moving a model out of the node changes nothing for callers.
- The upstream key is not the node key. It is resolved through `credential_ref` at call time and never appears in the inventory or the card.
- Report skill out of sample. The in-sample r of 0.47 drops to 0.34 under leave-one-out, and the model under-predicted 1997 and 2023, when a positive Indian Ocean Dipole added rain that ENSO alone does not explain.

### Case 7 — An analyst agent that writes Markdown

An agent is published as a `skill` with strict schemas, a pinned version and a checkable sample. Its output is a Markdown brief plus structured findings.

**Input:** region, year, ONI and the case 6 outlook (JSON) · **Output:** `{"markdown", "findings", "confidence", "agent"}`, saved as `out/brief_2025.md` · **Run:** `python c07_agent_brief/run.py`

The agent is rule-based, so every run gives the same text and an inspector can check it against a sample. To use a language model instead, keep the schemas, put the model id and prompt version in the `agent` block (the output schema pins it with `const`), and cap the text length as the `maxLength: 4000` does here.

Expected output (`out/brief_2025.md`):

```markdown
# Short-rains outlook, semi-arid eastern Kenya, Oct-Dec 2025

- ENSO-neutral conditions in Jul-Sep 2025 (ONI -0.33 C).
- Expected Oct-Dec rainfall: 304 mm (94% of the 1991-2020 normal), 80% range 139-470 mm.
- Tercile probabilities: below 34%, near 21%, above 44% normal.
- 7,870,861 people live in the area (WorldPop 2020).

**Confidence: low.** The model explains part of the year-to-year variation only (leave-one-out r = 0.341); the Indian Ocean Dipole, not in this model, also drives these rains.

*outlook-brief 1.0.0 (rules/1) using short-rains-outlook 1.0.0.*
```

- The population figure is the WorldPop 2020 total for the study box, read from GGPGNode; an agent should state only numbers it was given or computed.
- The near-normal tercile is narrow (252–323 mm) because the climatology is skewed, which is why it gets the smallest probability even though the expected total is 94% of normal.

## Part C — Time: one season to 76 years

Four cases work with time. A data card states its period and its interval (`P1M` for monthly), so a client can tell before any call whether the data covers the season it asks about. Case 8 looks at one season, case 9 at 44 years, case 10 at 76 years built from NetCDF, and case 11 shows how the series were pulled from GGPGNode.

### Case 8 — One season: the 2023 short rains

October–December 2023 brought 673 mm to semi-arid eastern Kenya: 207% of the 1991–2020 normal and the third-wettest season since 1981. The card's period tells a client before any call that 2025 is not covered.

**Input:** `data/chirps_eastern_kenya_monthly_1981_2024.csv` (528 months) · **Output:** one JSON report per season and year · **Run:** `python c08_season_2023/run.py`

The CSV is served as a `csv` data card. Its metadata gives the extent and the period, so the card carries a temporal block that `ContractValidator` can test:

```python
PERIOD = {"start": "1981-01-01T00:00:00Z", "end": "2024-12-31T23:59:59Z", "interval": "P1M"}
ResourceSpec(resource_id="data.chirps-eastern-kenya-monthly", kind="data", adapter="csv",
             path=CSV.name, license="CC0-1.0", version="chirps-3.0", ...,
             metadata={"spatial": SPACE, "temporal": PERIOD})
```

The operator `skill.rain-season` bounds its parameters to what the data can answer: `year` from 1981 to 2024 and `season` either `MAM` or `OND`. The client checks coverage first, then calls:

```python
card = GeoCard.from_dict(c.describe(geocards=["data.chirps-eastern-kenya-monthly"])["geocards"][0])
ContractValidator().check(card, bbox=SHORT_RAINS_BBOX, crs="EPSG:4326",
                          start="2023-10-01T00:00:00Z", end="2023-12-31T23:59:59Z")
c.execute("resource.skill.rain-season", params={"year": 2023, "season": "OND"})
```

Expected output:

```text
card covers OND 2023: True  Temporal overlap: card [1981-01-01T00:00:00Z .. 2024-12-31T23:59:59Z] overlaps request [2023-10-01T00:00:00Z .. 2023-12-31T23:59:59Z].
card covers OND 2025: False  Temporal mismatch: coverage does not overlap the requested window.
OND 2023: 672.51 mm = 207% of the 1991-2020 normal (324.6 mm), z = 2.28, rank 3 of 44
  month 10:    87.2 mm  (normal 59.1 mm)
  month 11:   466.1 mm  (normal 168.5 mm)
  month 12:   119.1 mm  (normal 97.1 mm)
MAM 2023: 340.23 mm = 137% of normal, rank 9
year 2025: [2003] Skill 'resource.skill.rain-season' failed: Instance violates declared execution contract
```

- November alone brought 466 mm, 2.8 times its normal; one month made the season.
- The normal and the standard deviation behind `z` come from 1991–2020, the WMO reference period, not from all 44 years. State the base period in every output, as `base_period` does here.
- The two refusals do different jobs. The contract check says no before any call, because the card ends in 2024. The schema's `maximum` refuses 2025 if a caller asks anyway (code 2003).

### Case 9 — Four decades: anomalies, trend and maize

The short rains show no trend over 1981–2024 (Sen's slope −0.9 mm per decade, Mann–Kendall p = 0.93). The wet seasons of 1997, 2019 and 2023 are extremes, not a drift. A 44-year result comes back as JSON rows and CSV text in one reply.

**Input:** case 8's data card, reused through `common.load_case`, and FAOSTAT maize yields for 1990–2023 · **Output:** `c09_rain_trend/out/ond_rainfall_1981_2024.csv` and a JSON summary per season · **Run:** `python c09_rain_trend/run.py`

`skill.rain-trend` takes a season and a range of years. It returns a row per year (total, anomaly, z), the trend statistics, and the same rows as CSV text, all in one result. The schema bounds `start` to 1981–2015 and `end` to 1990–2024, so no trend is computed from fewer than ten seasons.

![The 2023 short rains were the third-wettest since 1981: October–December rainfall per season, 1981–2024, against the 1991–2020 normal of 325 mm](img/ond_rainfall_1981_2024.svg)

*CHIRPS v3.0 area mean over 37.5–40.5°E, 3.5°S–0.5°N, 44 seasons, 1981–2024. The data are `c09_rain_trend/out/ond_rainfall_1981_2024.csv`, written by case 9.*

Three seasons stand far above the normal. The rest scatter around it with no drift, which is what the slopes below say in numbers.

Expected output:

```text
OND    normal  324.6 mm (sd 152.3); Sen   -0.9 mm/decade, OLS   +8.4, Mann-Kendall p = 0.927; wettest [1997, 2019, 2023], driest [1987, 2005, 1998]
       wrote c09_rain_trend/out/ond_rainfall_1981_2024.csv
MAM    normal  248.2 mm (sd  87.4); Sen   -9.6 mm/decade, OLS   -3.4, Mann-Kendall p = 0.401; wettest [2018, 1981, 1990], driest [1993, 2009, 2022]
annual normal  688.8 mm (sd 187.1); Sen   -8.2 mm/decade, OLS   +2.2, Mann-Kendall p = 0.8; wettest [1997, 2023, 2019], driest [2005, 2022, 1983]

Kenya maize yield 1990-2023: trend -0.02 t/ha per decade; links to rainfall after detrending:
  MAM rain: r = +0.29, permutation p = 0.097 (n = 34)
  OND rain of the year before: r = +0.23, permutation p = 0.192 (n = 34)
```

- For October–December the two slopes even disagree in sign (−0.9 against +8.4 mm per decade). Three extreme years pull the least-squares line, while Sen's median slope ignores them. With p = 0.93, neither is a trend.
- Schema defaults document the contract but are not filled in: the handler receives only what the caller sends. That is why `call()` always passes `start` and `end`.
- Maize: after the yield trend is removed, March–May rain goes with higher yields (r = +0.29), but a permutation test gives p = 0.097 over 34 years, and the previous short rains give even less (p = 0.19). Report these as weak associations, not as a yield model. This is why case 15 ends in a rainfall brief, not a maize forecast.

### Case 10 — Niño 3.4 from NetCDF, and its link to rainfall

An index computed from NOAA's 170 MB NetCDF file matches NOAA's published Oceanic Niño Index (ONI) to within 0.12 °C. Its July–September value already carries most of its link to the short rains: r = +0.47, against +0.52 in October–December.

**Input:** `sst.mnmean.nc` (ERSST v5, monthly, 2° grid) → `data/nino34_ersst_v5_1950_2025.csv` (912 months) · **Output:** El Niño and La Niña episodes as JSON; correlations with October–December rainfall · **Run:** `python c10_nino34/build_index.py --download` (optional; the CSV is bundled), then `python c10_nino34/run.py`

**Step 1, NetCDF to CSV.** rasterio opens a NetCDF variable as a raster with one band per month. The script reads the box 5°S–5°N, 170°W–120°W as a window and averages it with cos(latitude) weights:

```python
with rasterio.open(f'NETCDF:"{nc}":sst') as src:
    win = rasterio.windows.Window(cols[0], rows[0], len(cols), len(rows))
    for band in range(1, src.count + 1):
        a = src.read(band, window=win, masked=True)
        series.append((year, month, float((a * w).sum() / w[~a.mask].sum())))
```

Anomalies are taken against the 1991–2020 mean of each calendar month, and the ONI is their centred three-month mean.

**Step 2, publish and use.** The node serves the CSV as `data.nino34-monthly` (1950–2025, `P1M`) next to an operator, `skill.enso-episodes`, that applies NOAA's rule: ONI at or beyond ±0.5 °C for at least five overlapping seasons. The threshold and the minimum length are bounded parameters.

Expected output:

```text
912 months, 1950-1 to 2025-12
  ONI OND 1997: +2.35 here, +2.34 NOAA CPC
  ONI OND 2015: +2.57 here, +2.45 NOAA CPC
  ONI OND 2023: +1.92 here, +1.90 NOAA CPC
  ONI OND 2010: -1.64 here, -1.57 NOAA CPC
1981-2025: 12 El Nino and 15 La Nina episodes; strongest:
  El Nino  2015-FMA to 2016-MAM (14 seasons), peak +2.64 in 2015-NDJ
  El Nino  1997-AMJ to 1998-MAM (12 seasons), peak +2.35 in 1997-OND
  El Nino  1982-JJA to 1983-AMJ (11 seasons), peak +2.15 in 1983-DJF
  La Nina  1988-MAM to 1989-JJA (16 seasons), peak -1.99 in 1988-NDJ
ONI season vs eastern Kenya OND rainfall, 1981-2024:
  MJJ: r = +0.35, permutation p = 0.0223
  JJA: r = +0.43, permutation p = 0.0038
  JAS: r = +0.47, permutation p = 0.0017
  ASO: r = +0.50, permutation p = 0.0007
  SON: r = +0.52, permutation p = 0.0005
  OND: r = +0.52, permutation p = 0.0005
```

- The four seasons checked differ from NOAA's table by 0.01–0.12 °C. NOAA's base period moves every five years in earlier decades, and the edge cells of a 2° grid can be counted differently. Compare with the reference before you publish an index of your own.
- July–September is the last season known before the rains begin, so case 6's model uses it, giving up a little correlation for a forecast issued in time.
- The CSV and the operator sit on one node, and the operator reads only that node's file. A caller can trust that the episodes come from the series the card describes.

### Case 11 — Long series from GGPGNode's public products

Two loops of `layer.get` calls turn GGPGNode's global products into the bundled series. One gives Nairobi's population for each year 2000–2020, growing from 3.21 to 5.76 million, or 3.0% a year. The other gives CHIRPS rainfall for each of 528 months.

**Input:** GGPGNode cards `gh.data.ggpg.worldpop-1km-2020` and `gh.data.ggpg.chirps-monthly`, with a bounding box and a period per call · **Output:** `out/nairobi_population_2000_2020.csv` and `out/chirps_eastern_kenya_monthly_1981_2024.csv`, the same files as in `data/` · **Run:** `python c11_ggpg_series/run.py --node http://<ggpg-host>:9861` (key in `~/.config/geonexus/ggpg.key`)

GGPGNode clips a product to the request's box and period and returns the area total or mean in the result, so no raster is downloaded. The card goes in `geocards`, the area in `spatial` and the period in `temporal`, as in any GeoMCP call:

```python
res = c.execute("layer.get", geocards=["gh.data.ggpg.chirps-monthly"],
                spatial={"bbox": SHORT_RAINS_BBOX},
                temporal={"start": "2023-11-01", "end": "2023-11-30"})
port = next(iter(res["outputs"]["outputs"].values()))   # {"mean": ..., "path": ..., "summary": ...}
```

The 21 population calls run one after another. The 528 rainfall calls run four at a time, each with up to three attempts. A call took about 2.7 s, so the rainfall series takes about six minutes.

Expected output (shortened):

```text
GGPGNode: ok
2000: 3,207,633
...
2010: 4,402,968
...
2020: 5,756,653
wrote c11_ggpg_series/out/nairobi_population_2000_2020.csv
60/528 months
...
wrote c11_ggpg_series/out/chirps_eastern_kenya_monthly_1981_2024.csv
```

- The box total (5.76 million in 2020) is larger than the county totals of cases 2 and 4 (4.63 and 4.68 million), because the box takes in parts of Kiambu, Machakos and Kajiado. For an administrative figure, sum inside the polygon as case 4 does.
- Each year's WorldPop layer is modelled and adjusted to UN national totals. Treat the growth rate as an estimate, not a count.
- A month that still fails after three attempts stops the run instead of leaving a gap, so a series is either complete or absent.

## Part D — Admission, assistants, workflows and GeoHarness

Five cases take a working node to the people and programs that will use it. A rating says what is missing, an inspector and a reviewer admit the node, an AI assistant calls it over MCP, a recipe chains it with a second node, and GeoHarness imports it as a peer. Each case triggers on purpose the refusals that protect these steps.

### Case 12 — From not\_ready to a grade: rate, repair, rate again

The scanner's draft scores 24 and is `not_ready`, with three blockers on each resource. The owner's facts (licence, release, source) lift both data cards to grade C. The report then names the two checks that only a running node can pass.

**Input:** case 2's folder, scanned into a draft inventory · **Output:** `c12_rate_repair/out/draft/` and `out/complete/` (each with `announcement.json`, `assessment.json` and `remediation/TASKS.md`), and `out/samples/` · **Run:** `python c12_rate_repair/run.py`

1. Rate the draft offline: `geonode-factory inspect out/node/inventory.json --output out/draft`. readiness-v2 scores each dimension from 0 to 100 (metadata, provenance, publication, contract, reproducibility, and data completeness or compute capacity), gives a grade from A to D or `not_ready`, lists the blockers, and writes prioritised tasks to `remediation/TASKS.md`.
2. Repair: run case 2's `complete_inventory.py`, then add what the production profile asks for, and rate again:

```python
inv["revision"] = 2
inv["node"]["jurisdictions"] = ["KE"]
for r in inv["resources"]:
    if r["kind"] == "data":
        r["publication"].update(stage="stable", documentation="https://github.com/muyang/GeoNexus-SDK/tree/main/examples/case_studies",
                                reproducible_example="examples/case_studies/c02_folder_to_node/run.sh")
```

3. Check your own samples against a tool's contract before an inspector does: `geonode-repair check binding.json --input-sample in.json --output-sample out.json` exits 0 when every sample is valid and 1 otherwise.

Expected output:

```text
[draft] node: 24.0 not_ready
  data.kenya_counties.7c13a0f329                  28.75 not_ready (metadata 15.0, provenance -, publication 0.0, contract 100.0, reproducibility -, data_completeness 10.0)
      blocker: Provider and source reference are required by the production profile
      blocker: License or authorization terms are unspecified
      blocker: Provider release identity is unspecified; snapshot is not a release
  data.kenya_county_population_2020.2452eb26be    32.50 not_ready (...)
  compute.local                                   13.75 not_ready (...)
  tasks: ['P0: license_unknown (3)', 'P0: node_reachability_unverified (1)', 'P0: release_version_unknown (3)', 'P1: capacity_unverified (1)']
[complete] node: 30.0 not_ready
  data.kenya-counties                             62.00 C         (metadata 65.0, provenance 40.0, publication 85.0, contract 100.0, reproducibility -, data_completeness 30.0)
  data.kenya-county-population-2020               64.50 C         (metadata 75.0, provenance 40.0, publication 85.0, contract 100.0, reproducibility -, data_completeness 50.0)
  compute.local                                   31.75 D         (metadata 70.0, provenance 40.0, publication 0.0, contract 25.0, reproducibility -, compute_capacity 40.0)
  tasks: ['P0: node_reachability_unverified (1)', 'P1: capacity_unverified (1)']
geonode-repair check in.json: exit 0, all_samples_valid=True
geonode-repair check bad_in.json: exit 1, all_samples_valid=False
```

- The node stays `not_ready` after the repair. The two remaining tasks, reachability and capacity, are cleared only by an inspector probing the running node, which is case 13.
- The compute card stays at D: it has no tool to test, so its contract dimension stays at 25, and the script gave it no documentation.
- Dimensions shown as `-` are not assessed offline.
- A score is evidence for a reviewer, not an approval. Nothing in the SDK approves a node because its score is high.

### Case 13 — Probe, review and announce

A node's cards reach the admitted catalogue only after three people act: the owner announces, an inspector probes the running node with the owner's samples, and a reviewer approves the node and then each resource. The case runs all of it on one machine, including the refusals that keep these roles apart.

**Input:** node `ke-climate` with case 8's rainfall card and operator and case 6's model, and a reference registry · **Output:** a receipt, probe evidence, approvals, the admitted catalogue, a renewal and a new revision · **Run:** `python c13_review_announce/run.py`

`AdmissionService` keeps the state in SQLite, and `create_admission_app` serves it as the registry the node announces to. Roles are `Principal`s with scopes. The policy requires execution verified by a trusted inspector:

```python
policy = RatingPolicy(version="readiness-v2", require_execution_verified=True,
                      trusted_issuers={inspector.subject})
service = AdmissionService("out/admission.sqlite3", policy)
receipt = node.node.announce(registry_url, node.announcement(ttl_seconds=3600), api_key=owner_key)
proof = NodeVerifier(service, inspector, probe_client, max_probes=10).run("ke-climate", samples, authorized=True)
service.review("ke-climate", digest, reviewer, decision="approved",
               note="Probes pass; endpoint and contracts checked")
service.review("ke-climate", digest, reviewer, subject="resource", resource_id="skill.rain-season",
               decision="approved", note="Sample run meets its contract; scientific validity not assessed")
```

Expected output (the digest changes from run to run, because the endpoint's port does):

```text
receipt: ke-climate a4b55a3c7fb5 | node pending
1. announced                       node=pending   resources=['pending']
2. reviewer approves before any probe: refused - Current independent node checks must pass before approval
3. probes: health pass {'data.chirps-eastern-kenya-monthly': True, 'skill.rain-season': True, 'model.outlook-inproc': True} | approval: not_granted
4. owner approves own node: refused - Submitter cannot review their own node or resources
5a. node approved                  node=approved  resources=['pending']
5b. each resource approved         node=approved  resources=['approved']
   admitted catalogue: 3 items [('data.chirps-eastern-kenya-monthly', 'C', True), ('skill.rain-season', 'C', True), ('model.outlook-inproc', 'C', True)]
6. renewed, same digest: True
   after renewal                   node=approved  resources=['approved']
7. revision 1: refused - Admission submission returned HTTP 409
7. revision 2: accepted, new digest True
   after revision 2                node=pending   resources=['pending']
   admitted catalogue: 0 items []
```

- The announcement carries cards and contracts, never data, code or keys. Its digest leaves out timestamps, so renewing the lease before it expires keeps every approval.
- Changed content needs a new revision. The same revision with a changed description is refused (HTTP 409). Revision 2 is accepted but starts again at pending, and the admitted catalogue stays empty until it is reviewed.
- The owner is refused as a reviewer even with the `nodes:review` scope: no one reviews their own submission.
- Probes passing is not approval (`approval: not_granted`); a person still decides. A resource approval records that its sample met its contract, not that the science is right, and the note says so.

### Case 14 — Let an AI assistant call the node over MCP

`create_mcp_app()` serves the same resources as six official MCP tools, so any MCP client, an AI assistant included, can describe and run them with the node key. The results equal case 8's to the digit.

**Input:** MCP `tools/list` and `tools/call` over Streamable HTTP, with the key in `X-API-Key` · **Output:** the tool list and a `geo_execute` result as JSON · **Run:** `python c14_mcp_tools/run.py`

```python
from geonexus.mcp_client import MCPToolClient

with serve(node.create_mcp_app(), port) as url:        # or: geonode-factory serve inventory.json --protocol mcp
    mcp = MCPToolClient.http(f"{url}/mcp", headers={"X-API-Key": key})
    mcp.list_tools()
    mcp.call_tool("geo_execute", {"skill": "resource.skill.rain-season",
                                  "params": {"year": 2023, "season": "OND"}})
```

Expected output:

```text
MCP tools: ['geo_capabilities', 'geo_describe', 'geo_execute', 'geo_invoke', 'geo_plan', 'geo_health']
geo_capabilities -> skills: ['resource.data.chirps-eastern-kenya-monthly', 'resource.skill.rain-season']
geo_execute -> OND 2023: 672.51 mm, 207 % of normal, rank 3
wrong key, tools/list: 6 tools (listing is open; running is not)
wrong key, geo_execute: refused - MCPClientError

Assistant settings: Streamable HTTP at http://127.0.0.1:<port>/mcp with header X-API-Key: <node key>
```

To give Claude Code the node, for example: `claude mcp add --transport http ke-rain http://<host>:<port>/mcp --header "X-API-Key: <node key>"`.

- Listing tools works with a wrong key; running one is refused with HTTP 401. Keep secrets out of card names and descriptions.
- `MCPToolClient` opens a new session for each call, which makes it safe to use from several threads.
- The same class also works the other way: `MCPToolClient.register_into(node)` imports an external MCP server's tools as skills on a GeoNode.

### Case 15 — A two-node workflow: ENSO index → rainfall outlook → brief

One recipe runs across two approved nodes. The ENSO node gives the July–September ONI, and the outlook node turns it into an October–December forecast and a brief: 453.5 mm (140% of normal) for 2023 and 304.5 mm (94%) for 2025. Revoking the model's approval stops the same plan before it calls the model.

**Input:** `c15_workflow/recipe.yaml` with `{"year": 2023}` or `{"year": 2025}`, and two nodes admitted as in case 13 · **Output:** `out/result_<year>.json` (outputs and a result manifest) and `out/brief_<year>.md` · **Run:** `python c15_workflow/run.py`

The recipe declares each parameter once, with its bounds, and wires outputs to inputs with `step://` references (excerpt):

```yaml
id: recipe://geonexus-cases/short-rains-outlook@1.0.0
params:
  - name: year
    type: integer
    required: true
    minimum: 1981
    maximum: 2025
  - name: region
    type: string
    scope: fixed
    default: semi-arid eastern Kenya
steps:
  - id: s1
    kind: skill
    uses: skill.oni-season
    params: {year: "${params.year}", season: JAS}
  - id: s2
    kind: model
    uses: model.outlook-inproc
    depends_on: [s1]
    inputs: {oni_jas: step://s1/oni_c}
  - id: s3
    kind: skill
    uses: skill.outlook-brief
    depends_on: [s1, s2]
    inputs: {oni_jas: step://s1/oni_c, outlook: step://s2/outlook}
outputs:
  - {name: outlook, from: s2.outlook, role: data}
  - {name: brief, from: s3.markdown, role: knowledge, media_type: text/markdown}
```

`materialize()` checks the parameters and turns the recipe into a task graph with run ids and provenance. The case then maps each task to the approved node that holds its card and hands the steps to `GovernedExecutor`. Before each call, the executor re-reads the node's admitted announcement, checks the digest and the resource's eligibility, and validates the input and output against the bound schemas:

```python
plan = materialize(recipe, {"year": 2023}, run_id="run-2023")
steps = to_steps(plan, announcements)   # card -> approved node; step:// -> {"$step": "s1", "path": ["oni_c"]}
executor = GovernedExecutor(service, reviewer=reviewer, context_provider=lambda n, r: allowed,
                            client_factory=lambda n: client(n.endpoint, node_key()), max_calls=5)
result = executor.run(steps, synthetic=False)
```

Expected output (digests change from run to run):

```text
plan {'year': 2026}: refused - param_out_of_range: param 'year' must be <= 2025.0, got 2026
plan {'year': 2023, 'region': 'Nairobi'}: refused - param_fixed: param 'region' is fixed by the author at 'semi-arid eastern Kenya'

recipe://geonexus-cases/short-rains-outlook@1.0.0 year=2023: ONI(JAS) +1.32 -> 453.5 mm, 140% of normal, confidence low
  s1 on enso        skill.oni-season       manifest a1b5418cd1 output 6da1c4052c
  s2 on ke-outlook  model.outlook-inproc   manifest 9692d62163 output 95c02f0a70
  s3 on ke-outlook  skill.outlook-brief    manifest 9692d62163 output 9e666d25cb

recipe://geonexus-cases/short-rains-outlook@1.0.0 year=2025: ONI(JAS) -0.33 -> 304.5 mm, 94% of normal, confidence low
  s1 on enso        skill.oni-season       manifest a1b5418cd1 output 4314946a04
  s2 on ke-outlook  model.outlook-inproc   manifest 9692d62163 output 1a3e3c71b0
  s3 on ke-outlook  skill.outlook-brief    manifest 9692d62163 output 3b56a0c17a

after revoking the model: Execution denied: resource:model.outlook-inproc is not approved
```

- The case orchestrates from the client, so every step can be seen. A node bound to a recipe registry can also answer `geo.plan`, for approved recipes only (`docs/RECIPE.md`).
- `region` is fixed by the author because the model was trained for one area. Changing the name would not change the model, so the recipe refuses it.
- The executor follows only references to completed steps and never evaluates code from a plan.
- Access, budget and sovereignty decisions come from the host, here all allowed. An unknown decision counts as no.
- The result manifest names each step's node, card and manifest digest, with digests of the input and output. A later reader can tell which reviewed version produced a brief.

### Case 16 — Add your node to GeoHarness as a peer

GeoHarness imports a peer with three calls: `/health` names the node, `geo.describe` lists its cards, and each card goes into GeoHarness's registry. The case makes the same calls on your node first, so problems show up before GeoHarness sees them.

**Input:** a node started by the case, or the URL of any running node (`--check`) · **Output:** a checklist and the settings for GeoHarness · **Run:** `python c16_geoharness_peer/run.py`; for a real GeoHarness, `python c16_geoharness_peer/run.py --serve --public-url http://<address>:9842`

How GeoHarness connects to a node, from its `server/sdk/geonexus.ts`:

- **Configured peers:** `GH_PEERS="id=url,..."`. The variable replaces the built-in list, so repeat the peers already in use. Cards of a configured peer are imported as approved, because an admin configured it.
- **Onboarded peers:** an admin enters the endpoint under Settings → Onboard node. The cards arrive as pending for review.
- **Keys:** `GH_NODE_KEY_<ID>` or `~/.config/geonexus/<id>.key` on the GeoHarness machine, matched by the peer's URL. A 401 reply tells the admin which one to set.
- **Name:** the `node` field of `/health` becomes the node's name in GeoHarness, so give the declaration the peer id as its name. GGPGNode, for example, reports `ggpg`.

Expected output of the self-check:

```text
1. GET /health                -> node id in GeoHarness: 'ke-climate'
2. geo.describe (with key)    -> 4 cards to import, 4 skills
     data   data.chirps-eastern-kenya-monthly          licence CC0-1.0
     skill  skill.rain-season                          licence Apache-2.0
     model  model.outlook-inproc                       licence Apache-2.0
     skill  skill.outlook-brief                        licence Apache-2.0
     callable cards' endpoints: all on 127.0.0.1
3. geo.execute resource.skill.rain-season -> 200, season=OND, year=2023, total_mm=672.51, normal_mm=324.6
4. geo.execute without key    -> HTTP 401: GeoHarness then asks for GH_NODE_KEY_KE_CLIMATE or ~/.config/geonexus/ke-climate.key

all checks pass
```

The same check, read-only, against GGPGNode (`--check http://<ggpg-host>:9861 --key-name ggpg`) reports 322 cards to import, 13 skills and every callable card's endpoint on the node's own address.

- `--public-url` goes into every card's access block. A card that advertises `127.0.0.1` cannot be reached from another machine, and the check flags it.
- Catalogue-only cards (profile `catalog/1`) have no endpoint by design and are counted apart.
- Cards without a licence are imported anyway, but readiness counts a missing licence as a blocker (case 12), so the check notes them.
- `--check` makes only `/health` and `geo.describe` calls, so it is safe against a node in production.

## Reproducibility and troubleshooting

Every number in this document was produced by the code in `examples/case_studies/`. A fresh Python 3.12 environment with nothing but `requirements.txt` installed ran `python run_all.py` with every offline case passing on the first try. It resolved geonexus-sdk 1.1.4, fastapi 0.167.0, httpx 0.29.0, mcp 2.3.0, numpy 2.5.5, pyproj 3.8.0, rasterio 1.5.2 and shapely 2.2.0.

### Checklist

- [ ] Python 3.10 or later. The macOS system Python (3.9) stops at `No matching distribution found for mcp`.
- [ ] `pip install -r requirements.txt` installs the SDK from tag v1.1.4, not from a branch.
- [ ] `python run_all.py` prints `PASS` for cases 1–10 and 12–16, then `all checks pass`. It compares each case's output with the figures quoted here and keeps the full output in `logs/run_all/`.
- [ ] Results come from the bundled extracts in `data/`. Rebuilding them online (case 11, `data/build_data.py`) can change figures when the publishers revise CHIRPS, WorldPop or FAOSTAT, and OpenStreetMap changes daily. The SHA-256 a node reports for each file (case 2) tells you which snapshot a result came from.
- [ ] Statistical tests are seeded: permutation tests use 10,000 shuffles with seed 42.
- [ ] Some values change on every run by design: ports, manifest digests (the endpoint is part of the declaration), request ids and timestamps. `run_all.py` does not compare them.

### Troubleshooting

| You see | Why | What to do |
| --- | --- | --- |
| `Invalid JSON-RPC response envelope (status=401)` | Wrong or missing node key; the node refuses before JSON-RPC | Check `GEONEXUS_NODE_API_KEY`, or the key file named after the node |
| `[2001] Skill not found` | Wrong tool name. Factory tools are named `resource.<resource id>` | List the tools with `geo.capabilities` or `describe()` |
| `[2003] ... Instance violates declared execution contract` | The parameters, or the handler's result, fall outside the declared schema | Compare with the schemas `describe()` returns; test samples with `geonode-repair check` |
| `[2003] ... Resource execution failed; inspect private node logs` | The handler raised, or its code changed while the node ran | Read `logs/node.log`; after a code change, rebuild with a new revision |
| `HTTP execution endpoint is not explicitly allowlisted` when the node is built | An `http-json` endpoint is missing from `allowed_http_endpoints` | Add the exact URL to the inventory |
| `ContractResult(satisfied=False)` with `CRS incompatible` | The request's CRS differs from the card's | Reproject the request to the card's CRS |
| `404` for `/artifact` on a factory node | Factory nodes return results inline and serve no files | Put CSV or GeoJSON text in the result, as cases 4, 5 and 9 do |
| `Admission submission returned HTTP 409` | Changed content under the same revision | Raise `revision` in the inventory |
| `Current independent node checks must pass before approval` | A review came before the inspector's probes | Run `NodeVerifier` first |
| `Execution denied: resource:<id> is not approved` | `GovernedExecutor` found the resource pending or revoked | Review the current revision again |
| `param_out_of_range`, `param_fixed`, `param_missing` | A recipe parameter breaks its declared contract | Correct the parameters; fork the recipe to change a fixed one |
| MCP `tools/list` works but `tools/call` fails | Listing is open; running needs the key | Send `X-API-Key` in the MCP client's headers |
| GeoHarness logs `node needs an API key: set GH_NODE_KEY_<ID> or ~/.config/geonexus/<id>.key` | No key for that peer on the GeoHarness machine | Put the node's key there, mode 600 |

In v1.1.4 the client reports both a contract violation and a failed handler as code 2003. Only the message tells them apart; the node log has the details.
