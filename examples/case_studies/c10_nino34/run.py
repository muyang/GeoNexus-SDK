"""Case 10, step 2: publish the Nino 3.4 index (1950-2025) with an episode operator, check it, and measure its link to rainfall.

Input : data/nino34_ersst_v5_1950_2025.csv, made from NetCDF by build_index.py (step 1)
Output: El Nino and La Nina episodes as JSON; correlations of ONI with Oct-Dec rainfall
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, NINO34_BBOX, client, factory_node, free_port, node_key, serve  # noqa: E402
from rain_ops import load_monthly, pearson, permutation_p, season_totals  # noqa: E402

from geonexus.node_factory import ResourceSpec  # noqa: E402

CSV = DATA / "nino34_ersst_v5_1950_2025.csv"
SEASON = [
    "DJF",
    "JFM",
    "FMA",
    "MAM",
    "AMJ",
    "MJJ",
    "JJA",
    "JAS",
    "ASO",
    "SON",
    "OND",
    "NDJ",
]  # centred on month 1..12 (DJF on Jan)


def episodes(params, context):
    """CPC rule: ONI at or beyond +/-threshold for at least min_seasons consecutive overlapping seasons."""
    thr, need = params.get("threshold", 0.5), params.get("min_seasons", 5)
    first, last = params["start_year"], params["end_year"]
    series = [
        (int(r["year"]), int(r["month"]), float(r["oni_c"]))
        for r in csv.DictReader(CSV.open())
        if r["oni_c"] and first <= int(r["year"]) <= last
    ]
    found, run = [], []

    def close():
        if len(run) >= need:
            peak = max(run, key=lambda s: abs(s[2]))
            found.append(
                {
                    "phase": "El Nino" if peak[2] > 0 else "La Nina",
                    "start": f"{run[0][0]}-{SEASON[run[0][1] - 1]}",
                    "end": f"{run[-1][0]}-{SEASON[run[-1][1] - 1]}",
                    "seasons": len(run),
                    "peak_oni_c": peak[2],
                    "peak": f"{peak[0]}-{SEASON[peak[1] - 1]}",
                }
            )

    for s in series:
        sign = 1 if s[2] >= thr else -1 if s[2] <= -thr else 0
        if run and (sign == 0 or sign != (1 if run[-1][2] > 0 else -1)):
            close()
            run = []
        if sign:
            run.append(s)
    close()
    return {"threshold_c": thr, "min_seasons": need, "episodes": found}


PERIOD = {"start": "1950-01-01T00:00:00Z", "end": "2025-12-31T23:59:59Z", "interval": "P1M"}
resources = [
    ResourceSpec(
        resource_id="data.nino34-monthly",
        kind="data",
        adapter="csv",
        path=CSV.name,
        name="Nino 3.4 index, monthly 1950-2025 (ERSST v5)",
        description="Columns year, month, sst_c, anom_c (vs 1991-2020), oni_c (centred 3-month mean, deg C). "
        "Area-weighted mean over 5S-5N, 170W-120W.",
        license="public-domain",
        version="ersst-v5",
        provider="NOAA NCEI / PSL",
        source="https://psl.noaa.gov/data/gridded/data.noaa.ersst.v5.html",
        visibility="public",
        metadata={
            "spatial": {"bbox": NINO34_BBOX, "crs": "EPSG:4326"},
            "temporal": PERIOD,
            "tags": ["enso", "nino34", "oni", "monthly"],
        },
    ),
    ResourceSpec(
        resource_id="skill.enso-episodes",
        kind="skill",
        adapter="python",
        handler="episodes",
        name="El Nino and La Nina episodes",
        description="Episodes by the NOAA CPC rule from the node's ONI series.",
        license="Apache-2.0",
        version="1.0.0",
        provider="GeoNexus case studies",
        source="https://github.com/muyang/GeoNexus-SDK",
        visibility="public",
        input_schema={
            "type": "object",
            "required": ["start_year", "end_year"],
            "additionalProperties": False,
            "properties": {
                "start_year": {"type": "integer", "minimum": 1950, "maximum": 2025},
                "end_year": {"type": "integer", "minimum": 1950, "maximum": 2025},
                "threshold": {"type": "number", "minimum": 0.1, "maximum": 2.0},
                "min_seasons": {"type": "integer", "minimum": 1, "maximum": 12},
            },
        },
        output_schema={
            "type": "object",
            "required": ["episodes"],
            "properties": {"episodes": {"type": "array"}},
        },
        metadata={"temporal": PERIOD},
    ),
]
# NOAA CPC published ONI (https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt, read 2026-12-11)
CPC = {(1997, "OND"): 2.34, (2015, "OND"): 2.45, (2023, "OND"): 1.90, (2010, "OND"): -1.57}

if __name__ == "__main__":
    port = free_port()
    node = factory_node("enso", "ENSO index", resources, {"episodes": episodes}, port=port)
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        rows = c.execute("resource.data.nino34-monthly")["outputs"]["data"]["rows"]
        oni = {(int(r["year"]), int(r["month"])): float(r["oni_c"]) for r in rows if r["oni_c"]}
        print(
            f"{len(rows)} months, {rows[0]['year']}-{rows[0]['month']} to {rows[-1]['year']}-{rows[-1]['month']}"
        )
        for (y, s), ref in CPC.items():
            print(f"  ONI {s} {y}: {oni[(y, SEASON.index(s) + 1)]:+.2f} here, {ref:+.2f} NOAA CPC")
        ep = c.execute(
            "resource.skill.enso-episodes", params={"start_year": 1981, "end_year": 2025}
        )["outputs"]["episodes"]
        nino = [e for e in ep if e["phase"] == "El Nino"]
        nina = [e for e in ep if e["phase"] == "La Nina"]
        print(f"1981-2025: {len(nino)} El Nino and {len(nina)} La Nina episodes; strongest:")
        for e in sorted(ep, key=lambda e: -abs(e["peak_oni_c"]))[:4]:
            print(
                f"  {e['phase']:8} {e['start']} to {e['end']} ({e['seasons']} seasons), peak {e['peak_oni_c']:+.2f} in {e['peak']}"
            )

    # How early does ENSO tell us about the short rains? Correlate each season's ONI with Oct-Dec rainfall.
    ond = season_totals(load_monthly(DATA / "chirps_eastern_kenya_monthly_1981_2024.csv"), "OND")
    years = sorted(ond)
    print("ONI season vs eastern Kenya OND rainfall, 1981-2024:")
    for m in (6, 7, 8, 9, 10, 11):
        x = [oni[(y, m)] for y in years]
        r = pearson(x, [ond[y] for y in years])
        print(
            f"  {SEASON[m - 1]}: r = {r:+.2f}, permutation p = {permutation_p(x, [ond[y] for y in years]):.4f}"
        )
