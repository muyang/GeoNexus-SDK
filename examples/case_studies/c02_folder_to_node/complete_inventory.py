"""Fill the fields the scanner cannot know. Each value is a fact about the source, not a guess."""

import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
inv = json.loads(path.read_text())
KENYA = {"bbox": [33.9139, -4.7022, 41.9063, 5.4306], "crs": "EPSG:4326"}
facts = {
    "kenya_counties.geojson": dict(
        resource_id="data.kenya-counties",
        name="Kenya counties (47, ADM1)",
        description="County boundaries of Kenya, simplified to 0.01 degrees; property 'county' holds the name.",
        license="Public Domain",
        version="gbOpen-ADM1-KEN",
        provider="geoBoundaries (William & Mary geoLab)",
        source="https://www.geoboundaries.org",
        visibility="public",
        metadata={"spatial": {**KENYA, "geometry": "polygon"}, "tags": ["kenya", "adm1"]},
    ),
    "kenya_county_population_2020.csv": dict(
        resource_id="data.kenya-county-population-2020",
        name="Kenya population by county, 2020",
        description="Column population_2020: people per county, the sum of WorldPop 2020 1 km UN-adjusted "
        "counts inside each county polygon of data.kenya-counties.",
        license="CC-BY-4.0",
        version="worldpop-2020-1km-UNadj",
        provider="WorldPop, University of Southampton",
        source="doi:10.5258/SOTON/WP00671",
        visibility="public",
        metadata={
            "spatial": KENYA,
            "temporal": {"start": "2020-01-01T00:00:00Z", "end": "2020-12-31T23:59:59Z"},
            "tags": ["kenya", "population", "2020"],
        },
    ),
}
for r in inv["resources"]:
    if r["path"] in facts:
        r.update(facts[r["path"]])
        r["publication"]["stage"] = "experimental"
    elif r["kind"] == "compute":
        r.update(
            version="1",
            provider="GeoNexus case studies",
            license="Apache-2.0",
            source="https://github.com/muyang/GeoNexus-SDK",
        )
path.write_text(json.dumps(inv, indent=2))
print("completed", [r["resource_id"] for r in inv["resources"]])
