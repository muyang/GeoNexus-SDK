"""Case 4: a raster and polygons in, a table out. Population per Nairobi sub-county in 2020.

Input : data/nairobi_worldpop_2020.tif (WorldPop 1 km counts) + data/nairobi_subcounties.geojson
Output: JSON rows and out/nairobi_subcounty_population_2020.csv
"""

import csv
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, client, factory_node, free_port, node_key, out_dir, serve  # noqa: E402
from geo_ops import area_km2, zonal_sum  # noqa: E402

from geonexus.geomcp import GeoMCPClientError  # noqa: E402
from geonexus.node_factory import ResourceSpec  # noqa: E402

TIF, ZONES = DATA / "nairobi_worldpop_2020.tif", DATA / "nairobi_subcounties.geojson"
NAMES = sorted(f["properties"]["subcounty"] for f in json.loads(ZONES.read_text())["features"])


def subcounty_population(params, context):
    """Handler: params are already checked against input_schema; the result is checked against output_schema."""
    features = json.loads(ZONES.read_text())["features"]
    wanted = set(params.get("subcounties") or NAMES)
    features = [f for f in features if f["properties"]["subcounty"] in wanted]
    people = zonal_sum(TIF, features, "subcounty")
    rows = []
    for f in features:
        name, km2 = f["properties"]["subcounty"], area_km2(f["geometry"])
        rows.append(
            {
                "subcounty": name,
                "population": round(people[name]),
                "area_km2": round(km2, 2),
                "density_per_km2": round(people[name] / km2),
            }
        )
    rows.sort(key=lambda r: -r["density_per_km2"])
    result = {
        "year": 2020,
        "unit": "people",
        "rows": rows,
        "total": sum(r["population"] for r in rows),
    }
    if params.get("format") == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        result["csv"] = buf.getvalue()
    return result


ROW = {
    "type": "object",
    "required": ["subcounty", "population", "area_km2", "density_per_km2"],
    "additionalProperties": False,
    "properties": {
        "subcounty": {"type": "string"},
        "population": {"type": "integer", "minimum": 0},
        "area_km2": {"type": "number", "exclusiveMinimum": 0},
        "density_per_km2": {"type": "integer", "minimum": 0},
    },
}
COMMON = dict(provider="GeoNexus case studies", visibility="public")
resources = [
    ResourceSpec(
        resource_id="data.nairobi-subcounties",
        kind="data",
        adapter="geojson",
        path="nairobi_subcounties.geojson",
        name="Nairobi sub-counties (17, ADM2)",
        description="Constituency boundaries of Nairobi County; property 'subcounty'.",
        license="CC-BY-3.0-IGO",
        version="gbOpen-ADM2-KEN",
        source="https://www.geoboundaries.org",
        metadata={
            "spatial": {
                "bbox": [36.66, -1.45, 37.11, -1.16],
                "crs": "EPSG:4326",
                "geometry": "polygon",
            }
        },
        **{**COMMON, "provider": "geoBoundaries (William & Mary geoLab)"},
    ),
    # A raster is described with the catalog adapter: listed with its bands, not served as a file.
    ResourceSpec(
        resource_id="data.nairobi-worldpop-2020",
        kind="data",
        adapter="catalog",
        name="WorldPop 2020, Nairobi (1 km)",
        description="People per ~1 km cell, UN-adjusted, clipped to Nairobi County's bbox.",
        license="CC-BY-4.0",
        version="2020-1km-UNadj",
        source="doi:10.5258/SOTON/WP00671",
        metadata={
            "spatial": {
                "bbox": [36.65, -1.45, 37.11, -1.16],
                "crs": "EPSG:4326",
                "resolution": 0.008333,
            },
            "temporal": {"start": "2020-01-01T00:00:00Z", "end": "2020-12-31T23:59:59Z"},
            "bands": [{"name": "population", "dtype": "float32", "units": "people"}],
        },
        **{**COMMON, "provider": "WorldPop, University of Southampton"},
    ),
    ResourceSpec(
        resource_id="skill.subcounty-population",
        kind="skill",
        adapter="python",
        handler="subcounty_population",
        name="Population per sub-county",
        description="Sums WorldPop 2020 counts inside each sub-county, weighting cells by the share inside it.",
        license="Apache-2.0",
        version="1.0.0",
        source="https://github.com/muyang/GeoNexus-SDK",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "subcounties": {
                    "type": "array",
                    "items": {"enum": NAMES},
                    "minItems": 1,
                    "uniqueItems": True,
                },
                "format": {"enum": ["json", "csv"], "default": "json"},
            },
        },
        output_schema={
            "type": "object",
            "required": ["year", "unit", "rows", "total"],
            "properties": {
                "year": {"const": 2020},
                "unit": {"const": "people"},
                "rows": {"type": "array", "items": ROW},
                "total": {"type": "integer"},
                "csv": {"type": "string"},
            },
        },
        metadata={
            "spatial": {"bbox": [36.65, -1.45, 37.11, -1.16], "crs": "EPSG:4326"},
            "temporal": {"start": "2020-01-01T00:00:00Z", "end": "2020-12-31T23:59:59Z"},
        },
        **COMMON,
    ),
]

if __name__ == "__main__":
    port = free_port()
    node = factory_node(
        "nairobi-2020",
        "Nairobi 2020",
        resources,
        {"subcounty_population": subcounty_population},
        port=port,
    )
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        out = c.execute("resource.skill.subcounty-population", params={"format": "csv"})["outputs"]
        print(f"{len(out['rows'])} sub-counties, total {out['total']:,} people in {out['year']}")
        for r in out["rows"][:3] + out["rows"][-2:]:
            print(
                f"  {r['subcounty']:16} {r['population']:>9,}  {r['area_km2']:>7} km2  {r['density_per_km2']:>6,}/km2"
            )
        path = out_dir(__file__) / "nairobi_subcounty_population_2020.csv"
        path.write_text(out["csv"])
        print("wrote", path)
        two = c.execute(
            "resource.skill.subcounty-population", params={"subcounties": ["Kibra", "Westlands"]}
        )["outputs"]
        print("two only:", [(r["subcounty"], r["population"]) for r in two["rows"]])
        try:
            c.execute("resource.skill.subcounty-population", params={"subcounties": ["Mombasa"]})
        except GeoMCPClientError as e:
            print("not a Nairobi sub-county:", e)
