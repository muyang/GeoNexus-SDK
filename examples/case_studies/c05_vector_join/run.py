"""Case 5: GeoJSON in the request, GeoJSON back. Hospitals and people per Nairobi sub-county.

Input : a FeatureCollection of points sent by the caller (here, 284 OpenStreetMap hospitals)
Output: a FeatureCollection of the node's 17 sub-county polygons with hospitals, population and people per hospital
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, client, factory_node, free_port, node_key, out_dir, serve  # noqa: E402
from geo_ops import zonal_sum  # noqa: E402
from shapely.geometry import shape  # noqa: E402
from shapely.strtree import STRtree  # noqa: E402

from geonexus.geomcp import GeoMCPClientError  # noqa: E402
from geonexus.node_factory import ResourceSpec  # noqa: E402

TIF, ZONES = DATA / "nairobi_worldpop_2020.tif", DATA / "nairobi_subcounties.geojson"

POINT = {
    "type": "object",
    "required": ["type", "geometry"],
    "properties": {
        "type": {"const": "Feature"},
        "geometry": {
            "type": "object",
            "required": ["type", "coordinates"],
            "properties": {
                "type": {"const": "Point"},
                "coordinates": {
                    "type": "array",
                    "prefixItems": [
                        {"type": "number", "minimum": -180, "maximum": 180},
                        {"type": "number", "minimum": -90, "maximum": 90},
                    ],
                    "minItems": 2,
                },
            },
        },
    },
}
INPUT = {
    "type": "object",
    "required": ["points"],
    "additionalProperties": False,
    "properties": {
        "points": {
            "type": "object",
            "required": ["type", "features"],
            "properties": {
                "type": {"const": "FeatureCollection"},
                "features": {"type": "array", "items": POINT, "maxItems": 5000},
            },
        },
        "label": {"type": "string", "maxLength": 40, "default": "points"},
    },
}
OUTPUT = {
    "type": "object",
    "required": ["geojson", "outside"],
    "properties": {
        "geojson": {
            "type": "object",
            "required": ["type", "features"],
            "properties": {"type": {"const": "FeatureCollection"}},
        },
        "outside": {"type": "integer", "minimum": 0},
    },
}


def points_per_subcounty(params, context):
    label = params.get("label", "points")
    zones = json.loads(ZONES.read_text())["features"]
    people = zonal_sum(TIF, zones, "subcounty")
    polys = [shape(z["geometry"]) for z in zones]
    tree, counts, outside = STRtree(polys), [0] * len(zones), 0
    for f in params["points"]["features"]:
        pt = shape(f["geometry"])
        hit = [i for i in tree.query(pt) if polys[i].covers(pt)]
        if hit:
            counts[hit[0]] += 1
        else:
            outside += 1
    for z, n in zip(zones, counts, strict=False):
        pop = round(people[z["properties"]["subcounty"]])
        z["properties"].update(
            {label: n, "population_2020": pop, f"people_per_{label}": round(pop / n) if n else None}
        )
    return {"geojson": {"type": "FeatureCollection", "features": zones}, "outside": outside}


skill = ResourceSpec(
    resource_id="skill.points-per-subcounty",
    kind="skill",
    adapter="python",
    handler="points_per_subcounty",
    name="Points and people per Nairobi sub-county",
    description="Counts the caller's points in each Nairobi sub-county and adds WorldPop 2020 population; returns GeoJSON.",
    license="Apache-2.0",
    version="1.0.0",
    provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK",
    visibility="public",
    input_schema=INPUT,
    output_schema=OUTPUT,
    metadata={"spatial": {"bbox": [36.65, -1.45, 37.11, -1.16], "crs": "EPSG:4326"}},
)

if __name__ == "__main__":
    hospitals = json.loads((DATA / "nairobi_hospitals.geojson").read_text())
    port = free_port()
    node = factory_node(
        "nairobi-vector",
        "Nairobi vector operators",
        [skill],
        {"points_per_subcounty": points_per_subcounty},
        port=port,
    )
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        res = c.execute(
            "resource.skill.points-per-subcounty",
            params={"points": hospitals, "label": "hospitals"},
        )["outputs"]
        fc = res["geojson"]
        print(
            f"sent {len(hospitals['features'])} points; {len(fc['features'])} polygons back; {res['outside']} outside"
        )
        ranked = sorted(
            fc["features"], key=lambda f: -(f["properties"]["people_per_hospitals"] or 1e12)
        )
        for f in ranked[:3] + ranked[-2:]:
            p = f["properties"]
            print(
                f"  {p['subcounty']:16} hospitals {p['hospitals']:>3}  people/hospital {p['people_per_hospitals'] or '-':>7}"
            )
        path = out_dir(__file__) / "hospitals_per_subcounty.geojson"
        path.write_text(json.dumps(fc))
        print("wrote", path)
        try:
            c.execute(
                "resource.skill.points-per-subcounty",
                params={
                    "points": {
                        "type": "FeatureCollection",
                        "features": [
                            {
                                "type": "Feature",
                                "geometry": {"type": "Point", "coordinates": [3726000, -150000]},
                                "properties": {},
                            }
                        ],
                    }
                },
            )
        except GeoMCPClientError as e:
            print("projected coordinates:", e)
