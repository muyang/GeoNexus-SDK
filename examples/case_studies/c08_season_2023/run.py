"""Case 8: one season in one year. How wet were the 2023 short rains (Oct-Dec) in eastern Kenya?

Input : data/chirps_eastern_kenya_monthly_1981_2024.csv (served as a csv data card with its period)
Output: {"total_mm", "normal_mm", "percent_of_normal", "z", "rank", "months": [...]} as JSON
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import (  # noqa: E402
    DATA,
    SHORT_RAINS_BBOX,
    client,
    factory_node,
    free_port,
    node_key,
    serve,
)
from rain_ops import BASE, SEASONS, load_monthly, normal, season_totals  # noqa: E402

from geonexus.geocard import ContractValidator, GeoCard  # noqa: E402
from geonexus.geomcp import GeoMCPClientError  # noqa: E402
from geonexus.node_factory import ResourceSpec  # noqa: E402

CSV = DATA / "chirps_eastern_kenya_monthly_1981_2024.csv"
PERIOD = {"start": "1981-01-01T00:00:00Z", "end": "2024-12-31T23:59:59Z", "interval": "P1M"}
SPACE = {"bbox": SHORT_RAINS_BBOX, "crs": "EPSG:4326"}
FACTS = dict(
    provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK",
    visibility="public",
)


def season_report(params, context):
    monthly = load_monthly(CSV)
    season, year = params["season"], params["year"]
    totals = season_totals(monthly, season)
    mu, sd = normal(totals)
    ranked = sorted(totals, key=lambda y: -totals[y])
    months = [
        {
            "month": m,
            "rain_mm": monthly[(year, m)],
            "normal_mm": round(
                sum(monthly[(y, m)] for y in range(BASE[0], BASE[1] + 1)) / (BASE[1] - BASE[0] + 1),
                1,
            ),
        }
        for m in SEASONS[season]
    ]
    return {
        "season": season,
        "year": year,
        "total_mm": totals[year],
        "normal_mm": round(mu, 1),
        "percent_of_normal": round(100 * totals[year] / mu),
        "z": round((totals[year] - mu) / sd, 2),
        "rank": ranked.index(year) + 1,
        "of_years": len(ranked),
        "base_period": f"{BASE[0]}-{BASE[1]}",
        "months": months,
    }


resources = [
    ResourceSpec(
        resource_id="data.chirps-eastern-kenya-monthly",
        kind="data",
        adapter="csv",
        path=CSV.name,
        name="Monthly rainfall, semi-arid eastern Kenya, 1981-2024",
        description="Columns year, month, rain_mm: CHIRPS v3.0 monthly rainfall averaged over 37.5-40.5E, 3.5S-0.5N.",
        license="CC0-1.0",
        version="chirps-3.0",
        provider="Climate Hazards Center, UC Santa Barbara",
        source="https://data.chc.ucsb.edu/products/CHIRPS/v3.0/",
        visibility="public",
        metadata={"spatial": SPACE, "temporal": PERIOD, "tags": ["rainfall", "kenya", "monthly"]},
    ),
    ResourceSpec(
        resource_id="skill.rain-season",
        kind="skill",
        adapter="python",
        handler="season_report",
        name="Season total against the 1991-2020 normal",
        description="Total, percent of normal, standardised anomaly and rank of one season in one year.",
        license="Apache-2.0",
        version="1.0.0",
        **FACTS,
        input_schema={
            "type": "object",
            "required": ["year", "season"],
            "additionalProperties": False,
            "properties": {
                "year": {"type": "integer", "minimum": 1981, "maximum": 2024},
                "season": {"enum": ["MAM", "OND"]},
            },
        },
        output_schema={
            "type": "object",
            "required": ["total_mm", "normal_mm", "percent_of_normal", "z", "rank", "months"],
            "properties": {
                "total_mm": {"type": "number", "minimum": 0},
                "rank": {"type": "integer", "minimum": 1},
            },
        },
        metadata={"spatial": SPACE, "temporal": PERIOD},
    ),
]

if __name__ == "__main__":
    port = free_port()
    node = factory_node(
        "ke-rain", "Eastern Kenya rainfall", resources, {"season_report": season_report}, port=port
    )
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        card = GeoCard.from_dict(
            c.describe(geocards=["data.chirps-eastern-kenya-monthly"])["geocards"][0]
        )
        for label, (start, end) in {
            "OND 2023": ("2023-10-01T00:00:00Z", "2023-12-31T23:59:59Z"),
            "OND 2025": ("2025-10-01T00:00:00Z", "2025-12-31T23:59:59Z"),
        }.items():
            r = ContractValidator().check(
                card, bbox=SHORT_RAINS_BBOX, crs="EPSG:4326", start=start, end=end
            )
            print(f"card covers {label}: {r.satisfied}  {r.reasons[-1]}")
        r = c.execute("resource.skill.rain-season", params={"year": 2023, "season": "OND"})[
            "outputs"
        ]
        print(
            f"OND 2023: {r['total_mm']} mm = {r['percent_of_normal']}% of the {r['base_period']} normal "
            f"({r['normal_mm']} mm), z = {r['z']}, rank {r['rank']} of {r['of_years']}"
        )
        for m in r["months"]:
            print(f"  month {m['month']:>2}: {m['rain_mm']:7.1f} mm  (normal {m['normal_mm']} mm)")
        mam = c.execute("resource.skill.rain-season", params={"year": 2023, "season": "MAM"})[
            "outputs"
        ]
        print(
            f"MAM 2023: {mam['total_mm']} mm = {mam['percent_of_normal']}% of normal, rank {mam['rank']}"
        )
        try:
            c.execute("resource.skill.rain-season", params={"year": 2025, "season": "OND"})
        except GeoMCPClientError as e:
            print("year 2025:", e)
