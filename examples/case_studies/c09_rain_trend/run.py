"""Case 9: four decades of rainfall. Anomalies, trend and a test of the link to maize yields.

Input : 528 monthly values, 1981-2024 (data card) and FAOSTAT maize yields, 1990-2023 (annual)
Output: out/ond_rainfall_1981_2024.csv (one row per year) and a JSON summary of the trend
"""

import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import (  # noqa: E402
    DATA,
    client,
    factory_node,
    free_port,
    load_case,
    node_key,
    out_dir,
    serve,
)
from rain_ops import (  # noqa: E402
    load_monthly,
    mann_kendall_p,
    normal,
    ols_slope,
    pearson,
    permutation_p,
    season_totals,
    sen_slope,
)

from geonexus.node_factory import ResourceSpec  # noqa: E402

c08 = load_case("c08_season_2023")  # reuse case 8's data card, period and FACTS


def rain_trend(params, context):
    season, first, last = params["season"], params["start"], params["end"]
    totals = {
        y: v for y, v in season_totals(load_monthly(c08.CSV), season).items() if first <= y <= last
    }
    mu, sd = normal(totals)
    years, vals = list(totals), list(totals.values())
    rows = [
        {"year": y, "total_mm": v, "anomaly_mm": round(v - mu, 1), "z": round((v - mu) / sd, 2)}
        for y, v in totals.items()
    ]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    by = sorted(rows, key=lambda r: r["total_mm"])
    return {
        "season": season,
        "years": [first, last],
        "normal_mm": round(mu, 1),
        "sd_mm": round(sd, 1),
        "trend": {
            "sen_mm_per_decade": round(10 * sen_slope(years, vals), 1),
            "ols_mm_per_decade": round(10 * ols_slope(years, vals), 1),
            "mann_kendall_p": round(mann_kendall_p(vals), 3),
        },
        "wettest": [r["year"] for r in by[::-1][:5]],
        "driest": [r["year"] for r in by[:5]],
        "rows": rows,
        "csv": buf.getvalue(),
    }


skill = ResourceSpec(
    resource_id="skill.rain-trend",
    kind="skill",
    adapter="python",
    handler="rain_trend",
    name="Seasonal rainfall anomalies and trend",
    description="Season totals per year with anomalies against 1991-2020, Sen's slope, OLS slope and a Mann-Kendall test.",
    license="Apache-2.0",
    version="1.0.0",
    **c08.FACTS,
    input_schema={
        "type": "object",
        "required": ["season"],
        "additionalProperties": False,
        "properties": {
            "season": {"enum": ["MAM", "OND", "annual"]},
            "start": {"type": "integer", "minimum": 1981, "maximum": 2015, "default": 1981},
            "end": {"type": "integer", "minimum": 1990, "maximum": 2024, "default": 2024},
        },
    },
    output_schema={
        "type": "object",
        "required": ["trend", "rows", "csv"],
        "properties": {
            "trend": {"type": "object", "required": ["sen_mm_per_decade", "mann_kendall_p"]},
            "rows": {"type": "array", "minItems": 10},
        },
    },
    metadata={"spatial": c08.SPACE, "temporal": c08.PERIOD},
)


def call(c, season, start=1981, end=2024):
    # defaults in a schema document the contract; the handler receives only what the caller sends
    return c.execute(
        "resource.skill.rain-trend", params={"season": season, "start": start, "end": end}
    )["outputs"]


if __name__ == "__main__":
    port = free_port()
    node = factory_node(
        "ke-rain",
        "Eastern Kenya rainfall",
        [c08.resources[0], skill],
        {"rain_trend": rain_trend},
        port=port,
    )
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        for season in ("OND", "MAM", "annual"):
            r = call(c, season)
            t = r["trend"]
            print(
                f"{season:6} normal {r['normal_mm']:6.1f} mm (sd {r['sd_mm']:5.1f}); Sen {t['sen_mm_per_decade']:+6.1f} mm/decade, "
                f"OLS {t['ols_mm_per_decade']:+6.1f}, Mann-Kendall p = {t['mann_kendall_p']}; wettest {r['wettest'][:3]}, driest {r['driest'][:3]}"
            )
            if season == "OND":
                path = out_dir(__file__) / "ond_rainfall_1981_2024.csv"
                path.write_text(r["csv"])
                print("       wrote", path)

        # A second long series at a different resolution: annual maize yields, 1990-2023.
        maize = {
            int(r["year"]): float(r["yield_t_ha"])
            for r in csv.DictReader((DATA / "maize_east_africa_1990_2023.csv").open())
            if r["iso3"] == "KEN"
        }
        years = sorted(maize)
        b = ols_slope(years, [maize[y] for y in years])
        resid = [
            maize[y] - (sum(maize.values()) / len(maize) + b * (y - sum(years) / len(years)))
            for y in years
        ]
        print(
            f"\nKenya maize yield {years[0]}-{years[-1]}: trend {10 * b:+.2f} t/ha per decade; links to rainfall after detrending:"
        )
        for season, lag in (("MAM", 0), ("OND", 1)):
            rows = {row["year"]: row["total_mm"] for row in call(c, season, 1989, 2024)["rows"]}
            x = [rows[y - lag] for y in years]
            print(
                f"  {season} rain{' of the year before' if lag else ''}: r = {pearson(x, resid):+.2f}, "
                f"permutation p = {permutation_p(x, resid):.3f} (n = {len(years)})"
            )
