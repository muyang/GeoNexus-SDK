"""Case 11: pull long series from GGPGNode's public products over GeoMCP.

* WorldPop 1 km population of Nairobi County, every year 2000-2020 (21 calls)
* CHIRPS v3 rainfall over semi-arid eastern Kenya, every month 1981-2024 (528 calls)

GGPGNode clips each product to the request bbox and period and returns the area total
(population) or area mean (rainfall) with the result, so no raster has to be downloaded.

    python c11_ggpg_series/run.py --node http://<ggpg-host>:9861 [--what worldpop|chirps|all]
"""

from __future__ import annotations

import argparse
import calendar
import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import NAIROBI_BBOX, SHORT_RAINS_BBOX, client, out_dir, read_key  # noqa: E402

from geonexus.geomcp import GeoMCPClientError  # noqa: E402

WORLDPOP = "gh.data.ggpg.worldpop-1km-2020"
CHIRPS = "gh.data.ggpg.chirps-monthly"


def layer(c, card, bbox, start, end, retries=3):
    """One layer.get call; returns the single output port of the result."""
    for attempt in range(retries):
        try:
            res = c.execute(
                "layer.get",
                geocards=[card],
                spatial={"bbox": bbox},
                temporal={"start": start, "end": end},
            )
            return next(iter(res["outputs"]["outputs"].values()))
        except GeoMCPClientError as exc:
            if attempt == retries - 1:
                raise
            print(f"  retry {start}: {exc}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))


def worldpop(c, out: Path) -> Path:
    rows = []
    for year in range(2000, 2021):
        port = layer(c, WORLDPOP, NAIROBI_BBOX, f"{year}-01-01", f"{year}-12-31")
        rows.append(
            {
                "year": year,
                "population": round(port["total"]),
                "source": "WorldPop 1 km UN-adjusted",
            }
        )
        print(f"{year}: {rows[-1]['population']:,}")
    path = out / "nairobi_population_2000_2020.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return path


def chirps(c, out: Path, first=1981, last=2024, workers=4) -> Path:
    months = [(y, m) for y in range(first, last + 1) for m in range(1, 13)]

    def one(ym):
        y, m = ym
        end = calendar.monthrange(y, m)[1]
        port = layer(c, CHIRPS, SHORT_RAINS_BBOX, f"{y}-{m:02d}-01", f"{y}-{m:02d}-{end}")
        return {"year": y, "month": m, "rain_mm": round(port["mean"], 2)}

    with ThreadPoolExecutor(workers) as pool:
        rows = []
        for i, row in enumerate(pool.map(one, months), 1):
            rows.append(row)
            if i % 60 == 0:
                print(f"{i}/{len(months)} months")
    path = out / f"chirps_eastern_kenya_monthly_{first}_{last}.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["year", "month", "rain_mm"])
        w.writeheader()
        w.writerows(rows)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--node", default="http://127.0.0.1:9861", help="GGPGNode base URL")
    ap.add_argument(
        "--key-name",
        default="ggpg",
        help="reads ~/.config/geonexus/<name>.key or GEONEXUS_KEY_<NAME>",
    )
    ap.add_argument("--what", choices=["worldpop", "chirps", "all"], default="all")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    out = a.out or out_dir(__file__)
    out.mkdir(parents=True, exist_ok=True)
    with client(a.node, read_key(a.key_name), timeout=300) as c:
        print("GGPGNode:", c.health().get("status"))
        if a.what in ("worldpop", "all"):
            print("wrote", worldpop(c, out))
        if a.what in ("chirps", "all"):
            print("wrote", chirps(c, out, workers=a.workers))


if __name__ == "__main__":
    main()
