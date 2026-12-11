# GeoNexus SDK v1.1.4: developer case studies

Sixteen runnable cases, from one GeoCard to a two-node workflow in GeoHarness. They follow one thread: in East
Africa, El Niño tends to bring wet short rains (October to December). The cases describe and publish the data,
operators, models and agents that turn that link into a seasonal outlook, check them, and connect them.

## Run them

Python 3.10 or newer (tested with 3.12; the macOS system Python 3.9 is too old for `mcp`).

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # GeoNexus SDK v1.1.4 with [server,mcp,geo]
python run_all.py                        # cases 1-10 and 12-16, offline, under a minute
```

`run_all.py` runs each case and checks the numbers the write-up quotes (rows, totals, ranks, error codes).
Each case also runs alone: `python c08_season_2023/run.py`, or `bash c02_folder_to_node/run.sh`.
Every case writes to its own `out/` folder; node logs (tracebacks of failed calls included) go to `logs/node.log`.

## The cases

| # | Folder | What you do | In → out | Time |
|---|---|---|---|---|
| 1 | `c01_first_geocard` | Describe a dataset as a GeoCard, validate it, test it against requests | GeoJSON → GeoCard JSON | 2020 |
| 2 | `c02_folder_to_node` | Turn a folder into a running node; call it with curl and Python | GeoJSON + CSV → GeoMCP rows | 2020 |
| 3 | `c03_function_operator` | Publish a Python function as an operator | JSON array → JSON array | 2015-2025 |
| 4 | `c04_raster_zonal` | Raster and polygons in, a table out (zonal sums) | GeoTIFF + GeoJSON → JSON, CSV | 2020 |
| 5 | `c05_vector_join` | The caller sends GeoJSON; the node joins and returns GeoJSON | GeoJSON points → GeoJSON polygons | 2020 |
| 6 | `c06_outlook_model` | One model, served in-process and behind an HTTP service with a secret | JSON → JSON forecast | one season |
| 7 | `c07_agent_brief` | Publish an agent; it turns model output into a brief | JSON → Markdown | 2025 |
| 8 | `c08_season_2023` | One season of one year against its 30-year normal | CSV card → JSON | 2023 |
| 9 | `c09_rain_trend` | Four decades: anomalies, trend, link to maize yields | CSV → CSV + JSON | 1981-2024 |
| 10 | `c10_nino34` | NetCDF to an index; episodes; correlation with rainfall | NetCDF → CSV → JSON | 1950-2025 |
| 11 | `c11_ggpg_series` | Pull long series from GGPGNode's public products (online) | GeoMCP → CSV | 1981-2024 |
| 12 | `c12_rate_repair` | Rate a draft node, repair what the rating names, rate again | inventory → assessment, TASKS.md | - |
| 13 | `c13_review_announce` | Probe, review, approve and announce; renew; publish a revision | announcement → admitted catalogue | - |
| 14 | `c14_mcp_tools` | Serve the same node as MCP tools for an AI assistant | MCP → JSON | 2023 |
| 15 | `c15_workflow` | A recipe across two approved nodes: ENSO index → outlook → brief | recipe YAML → outlook, Markdown, manifest | 2023, 2025 |
| 16 | `c16_geoharness_peer` | Add your node to GeoHarness as a peer; check any running node | GeoMCP → GeoHarness catalogue | - |

Cases reuse each other through `common.load_case`: case 9 uses case 8's data card, case 13 uses cases 6 and 8,
case 15 uses cases 6, 7 and 10. Case 12 reads the draft inventory that case 2 writes.

## Keys

- A node started by a case uses `GEONEXUS_NODE_API_KEY` if set, otherwise a random key for that run.
  Keys are never written to disk by the cases and never printed.
- Keys of other nodes (GGPGNode in case 11, peers in case 16) come from `GEONEXUS_KEY_<NAME>` or
  `~/.config/geonexus/<name>.key`, the same files GeoHarness reads.

## Online parts

| What | Needs | Command |
|---|---|---|
| Case 11, rebuild the long series | GGPGNode and its key | `python c11_ggpg_series/run.py --node http://<ggpg-host>:9861` |
| Rebuild the other extracts in `data/` | GGPGNode and its key | `python data/build_data.py --node http://<ggpg-host>:9861` |
| Case 10 step 1, Niño 3.4 from NetCDF | `sst.mnmean.nc` (NOAA PSL ERSST v5, ~170 MB) | `python c10_nino34/build_index.py --download` or `--netcdf sst.mnmean.nc` |
| Case 16 against a real GeoHarness | a reachable address (e.g. Tailscale) | `python c16_geoharness_peer/run.py --serve --public-url http://<address>:9842` |

The extracts in `data/` are committed (under 200 KB), so every offline case gives the same numbers on any
machine. Sources and licences: [`data/SOURCES.md`](data/SOURCES.md).

## Layout

```
common.py      paths, study areas, keys, serve(), client(), factory_node(), load_case()
geo_ops.py     area_km2, coverage (sub-cell weights), zonal_sum
rain_ops.py    season totals, 1991-2020 normals, Sen slope, Mann-Kendall, permutation test
data/          the extracts every case reads, build_data.py, SOURCES.md
cNN_*/         one case each: run.py (or run.sh), helpers, out/
legacy/        earlier scenario demos (amazon_ndvi, federated, stac, ogc, …),
               kept runnable and moved here so `examples/` has one entry point
run_all.py     runs the cases and checks their key results
```

`legacy/` is not part of the numbered curriculum: those demos predate it, each is
self-contained, and they are still executed by CI's path checks. Run one the same
way as before, e.g. `python case_studies/legacy/amazon_ndvi/run_demo.py`.
