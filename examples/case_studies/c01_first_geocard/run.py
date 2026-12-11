"""Case 1: describe a dataset as a GeoCard, validate it, and ask whether it covers a request.

Input : data/kenya_counties.geojson (47 county polygons)
Output: out/kenya_counties.geocard.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, NAIROBI_BBOX, out_dir  # noqa: E402

from geonexus.geocard import (  # noqa: E402
    ContractValidator,
    GeoCard,
    GeoCardBuilder,
    validate_card_schema,
)

# 1. Read the facts from the file itself rather than typing them: extent, count, fields.
fc = json.loads((DATA / "kenya_counties.geojson").read_text())
xs, ys = [], []
for f in fc["features"]:
    for ring in (
        r
        for poly in (
            f["geometry"]["coordinates"]
            if f["geometry"]["type"] == "MultiPolygon"
            else [f["geometry"]["coordinates"]]
        )
        for r in poly
    ):
        xs += [p[0] for p in ring]
        ys += [p[1] for p in ring]
bbox = [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]

# 2. Build the card. Each call fills one section of the GeoCard.
card = (
    GeoCardBuilder(
        id="data.kenya-counties",
        type="data",
        name="Kenya counties (47, ADM1)",
        description=f"{len(fc['features'])} county boundaries of Kenya, simplified to 0.01 degrees, "
        "with the county name in the 'county' property.",
    )
    .spatial(bbox=bbox, crs="EPSG:4326", geometry="polygon")
    .provenance(
        provider="geoBoundaries (William & Mary geoLab)",
        source="https://www.geoboundaries.org",
        lineage="gbOpen ADM1 for KEN, served by GGPGNode, simplified with shapely (0.01 deg)",
    )
    .license(name="Public Domain", url="https://www.geoboundaries.org")
    .access(protocol="file", format="application/geo+json")
    .tag("kenya", "admin-boundaries", "adm1")
    .build()
)

# 3. Validate against the official JSON Schema and save.
report = validate_card_schema(card.to_dict())
print("schema valid:", report.valid, report.errors)
path = out_dir(__file__) / "kenya_counties.geocard.json"
path.write_text(card.to_json())
print("wrote", path)

# 4. A card can be loaded back and checked against requests before anything runs.
card = GeoCard.from_dict(json.loads(path.read_text()))
v = ContractValidator()
for label, kwargs in {
    "Nairobi, WGS 84": dict(bbox=NAIROBI_BBOX, crs="EPSG:4326"),
    "Lima, Peru": dict(bbox=[-77.1, -12.1, -76.9, -11.9], crs="EPSG:4326"),
    "Nairobi, Web Mercator": dict(bbox=[4080000, -161000, 4131000, -129000], crs="EPSG:3857"),
}.items():
    r = v.check(card, **kwargs)
    print(f"{label:24} satisfied={r.satisfied} reasons={r.reasons} warnings={r.warnings}")
