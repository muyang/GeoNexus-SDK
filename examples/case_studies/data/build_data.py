"""Rebuild the bundled extracts in this folder from GGPGNode (GeoMCP) and NOAA ERSST.

You do not need to run this: the extracts are committed so that the cases run offline.
It documents exactly where each file came from and lets you rebuild or move the study area.

    python data/build_data.py --node http://<ggpg-host>:9861

Needs the `geo` extra (rasterio, shapely, numpy) and a GGPGNode key (~/.config/geonexus/ggpg.key).
The rainfall and population series come from case 11; the Nino 3.4 series from case 10.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import httpx
import rasterio
from rasterio.features import geometry_mask
from shapely.geometry import mapping, shape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, NAIROBI_BBOX, client, read_key  # noqa: E402

KENYA_BBOX = [33.89, -4.68, 41.89, 5.04]
EAST_AFRICA_BBOX = [29.0, -12.0, 48.0, 15.0]
COUNTRIES = {"KEN": "Kenya", "TZA": "Tanzania", "UGA": "Uganda", "ETH": "Ethiopia"}


def fetch(node: str, key: str, port: dict) -> bytes:
    """A result file: read it directly when the node runs on this machine, else through GET /artifact."""
    path = Path(port["path"])
    if path.exists():
        return path.read_bytes()
    r = httpx.get(
        f"{node}/artifact",
        params={"path": port["path"]},
        headers={"X-API-Key": key},
        timeout=300,
        trust_env=False,
    )
    r.raise_for_status()
    return r.content


def layer(c, card, bbox, params=None, temporal=None):
    res = c.execute(
        "layer.get", geocards=[card], spatial={"bbox": bbox}, params=params or {}, temporal=temporal
    )
    return next(iter(res["outputs"]["outputs"].values()))


def slim(features, keep, tolerance, digits=4):
    out = []
    for f in features:
        g = shape(f["geometry"])
        if tolerance:
            g = g.simplify(tolerance, preserve_topology=True)
        geom = json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), digits))
        out.append(
            {
                "type": "Feature",
                "properties": {k: f["properties"].get(k) for k in keep},
                "geometry": geom,
            }
        )
    return {"type": "FeatureCollection", "features": out}


def write_json(name, value):
    (DATA / name).write_text(json.dumps(value, separators=(",", ":"), ensure_ascii=False))
    print("wrote", name, (DATA / name).stat().st_size, "bytes")


def zonal_sum(tif_bytes, features, name_key):
    with rasterio.MemoryFile(tif_bytes) as mem, mem.open() as src:
        a = src.read(1, masked=True).filled(0).astype("float64")
        rows = []
        for f in features:
            inside = ~geometry_mask(
                [f["geometry"]], out_shape=a.shape, transform=src.transform, all_touched=False
            )
            rows.append(
                {"name": f["properties"][name_key], "population": int(round(a[inside].sum()))}
            )
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default="http://127.0.0.1:9861")
    ap.add_argument("--key-name", default="ggpg")
    a = ap.parse_args()
    key = read_key(a.key_name)
    with client(a.node, key, timeout=600) as c:
        # Kenya's 47 counties (geoBoundaries ADM1) and their WorldPop 2020 totals
        counties = json.loads(
            fetch(a.node, key, layer(c, "gh.data.ggpg.ne-admin1", KENYA_BBOX, {"place": "ne0:KEN"}))
        )
        counties = slim(
            sorted(counties["features"], key=lambda f: f["properties"]["name_en"]),
            ["name_en", "iso3"],
            0.01,
        )
        for f in counties["features"]:
            f["properties"] = {
                "county": f["properties"]["name_en"],
                "iso3": f["properties"]["iso3"],
            }
        write_json("kenya_counties.geojson", counties)
        pop = fetch(
            a.node,
            key,
            layer(
                c,
                "gh.data.ggpg.worldpop-1km-2020",
                KENYA_BBOX,
                temporal={"start": "2020-01-01", "end": "2020-12-31"},
            ),
        )
        rows = zonal_sum(pop, counties["features"], "county")
        with (DATA / "kenya_county_population_2020.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["county", "population_2020"])
            w.writerows([[r["name"], r["population"]] for r in rows])
        print("wrote kenya_county_population_2020.csv")

        # Nairobi: constituencies (geoBoundaries ADM2), hospitals (OSM), WorldPop 2020 raster
        subs = json.loads(fetch(a.node, key, layer(c, "gh.data.ggpg.gb-adm2", NAIROBI_BBOX)))
        subs = [f for f in subs["features"] if f["properties"].get("parent") == "Nairobi"]
        subs = slim(sorted(subs, key=lambda f: f["properties"]["name_en"]), ["name_en"], 0.0005, 5)
        for f in subs["features"]:
            f["properties"] = {"subcounty": f["properties"]["name_en"]}
        write_json("nairobi_subcounties.geojson", subs)
        from shapely.ops import unary_union

        nairobi = unary_union([shape(f["geometry"]) for f in subs["features"]])
        hosp = json.loads(fetch(a.node, key, layer(c, "gh.data.ggpg.osm-hospitals", NAIROBI_BBOX)))
        keep = []
        for f in hosp["features"]:
            g = shape(f["geometry"])
            pt = g if g.geom_type == "Point" else g.representative_point()
            if nairobi.contains(pt):
                keep.append(
                    {
                        "type": "Feature",
                        "properties": {
                            "osm_id": f["properties"]["id"],
                            "name": f["properties"].get("name"),
                        },
                        "geometry": {
                            "type": "Point",
                            "coordinates": [round(pt.x, 5), round(pt.y, 5)],
                        },
                    }
                )
        write_json(
            "nairobi_hospitals.geojson",
            {
                "type": "FeatureCollection",
                "features": sorted(keep, key=lambda f: f["properties"]["osm_id"]),
            },
        )
        tif = fetch(
            a.node,
            key,
            layer(
                c,
                "gh.data.ggpg.worldpop-1km-2020",
                NAIROBI_BBOX,
                temporal={"start": "2020-01-01", "end": "2020-12-31"},
            ),
        )
        (DATA / "nairobi_worldpop_2020.tif").write_bytes(tif)
        print("wrote nairobi_worldpop_2020.tif", len(tif), "bytes")

        # FAOSTAT maize, four East African countries, every year 1990-2023
        rows = []
        for year in range(1990, 2024):
            port = layer(
                c,
                "gh.data.ggpg.fao-maize",
                EAST_AFRICA_BBOX,
                temporal={"start": f"{year}-01-01", "end": f"{year}-12-31"},
            )
            feats = (
                port.get("preview", {}).get("geojson", {}).get("features")
                or json.loads(fetch(a.node, key, port))["features"]
            )
            for f in feats:
                p = f["properties"]
                iso = p.get("iso3") or p.get("ISO_A3") or p.get("iso_a3")
                if iso in COUNTRIES and p.get("year") == year:
                    rows.append(
                        {
                            "year": year,
                            "iso3": iso,
                            "country": COUNTRIES[iso],
                            "production_t": p.get("value"),
                            "area_ha": p.get("area_ha"),
                            "yield_t_ha": round(p["yield_kg_ha"] / 1000, 3)
                            if p.get("yield_kg_ha")
                            else None,
                        }
                    )
        rows.sort(key=lambda r: (r["iso3"], r["year"]))
        with (DATA / "maize_east_africa_1990_2023.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print("wrote maize_east_africa_1990_2023.csv", len(rows), "rows")


if __name__ == "__main__":
    main()
