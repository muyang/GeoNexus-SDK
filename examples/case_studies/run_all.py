"""Run the case studies in order and check each one's key results.

    python run_all.py              # cases 1-10 and 12-16: offline, about 30 s
    python run_all.py --online     # also case 11 (needs GGPGNode and its key; about 6 minutes)
    python run_all.py --only 8,9   # some cases

Case 12 reads the draft inventory case 2 writes, so run case 2 first (the default order does).
Each case's full output goes to logs/run_all/<case>.txt. Exit status 1 if any case fails a check.
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (folder, entry point, strings its output must contain: the numbers the write-up quotes)
CASES = [
    (
        "c01_first_geocard",
        "run.py",
        ["schema valid: True", "satisfied=True", "satisfied=False", "CRS incompatible"],
    ),
    (
        "c02_folder_to_node",
        "run.sh",
        [
            "rows: 47 | sha256: 5f8fd19ba173",
            "Kenya total 2020: 53,294,149",
            "code 2001",
            "code 2003",
            "without a key: HTTP 401",
            "status=401",
        ],
    ),
    (
        "c03_function_operator",
        "run.py",
        [
            "OND 2015: +2.57  El Nino",
            "OND 2023: +1.92  El Nino",
            "OND 2025: -0.62  La Nina",
            "inspect private node logs",
        ],
    ),
    (
        "c04_raster_zonal",
        "run.py",
        ["17 sub-counties, total 4,679,490", "75,684/km2", "('Kibra', 220060)"],
    ),
    (
        "c05_vector_join",
        "run.py",
        ["sent 284 points; 17 polygons back; 0 outside", "122018", "projected coordinates: [2003]"],
    ),
    (
        "c06_outlook_model",
        "run.py",
        [
            "r(LOO) = 0.341",
            "not explicitly allowlisted",
            "+1.32 -> 453.5 mm [287.5, 619.5]",
            "-0.33 -> 304.5 mm",
            "upstream refuses the old key: [2003]",
        ],
    ),
    (
        "c07_agent_brief",
        "run.py",
        ["below 34%, near 21%, above 44%", "7,870,861 people", "confidence: low"],
    ),
    (
        "c08_season_2023",
        "run.py",
        [
            "OND 2023: 672.51 mm = 207%",
            "rank 3 of 44",
            "card covers OND 2025: False",
            "MAM 2023: 340.23 mm",
        ],
    ),
    (
        "c09_rain_trend",
        "run.py",
        [
            "Mann-Kendall p = 0.927",
            "wettest [1997, 2019, 2023]",
            "r = +0.29, permutation p = 0.097",
        ],
    ),
    (
        "c10_nino34",
        "run.py",
        ["+1.92 here, +1.90 NOAA CPC", "12 El Nino and 15 La Nina", "JAS: r = +0.47"],
    ),
    ("c11_ggpg_series", "run.py", ["GGPGNode: ok", "wrote"]),
    (
        "c12_rate_repair",
        "run.py",
        [
            "[draft] node: 24.0 not_ready",
            "62.00 C",
            "64.50 C",
            "exit 0, all_samples_valid=True",
            "exit 1, all_samples_valid=False",
        ],
    ),
    (
        "c13_review_announce",
        "run.py",
        [
            "checks must pass before approval",
            "Submitter cannot review",
            "admitted catalogue: 3 items",
            "renewed, same digest: True",
            "revision 1: refused",
            "admitted catalogue: 0 items",
        ],
    ),
    (
        "c14_mcp_tools",
        "run.py",
        ["'geo_execute'", "OND 2023: 672.51 mm", "wrong key, geo_execute: refused"],
    ),
    (
        "c15_workflow",
        "run.py",
        [
            "param_out_of_range",
            "param_fixed",
            "+1.32 -> 453.5 mm",
            "-0.33 -> 304.5 mm",
            "model.outlook-inproc is not approved",
        ],
    ),
    (
        "c16_geoharness_peer",
        "run.py",
        [
            "node id in GeoHarness: 'ke-climate'",
            "4 cards to import",
            "without key    -> HTTP 401",
            "all checks pass",
        ],
    ),
]
ONLINE = {"c11_ggpg_series"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--online", action="store_true", help="also run the cases that call GGPGNode")
    ap.add_argument("--only", help="comma-separated case numbers, e.g. 8,9")
    a = ap.parse_args()
    only = {int(x) for x in a.only.split(",")} if a.only else None
    logs = HERE / "logs" / "run_all"
    logs.mkdir(parents=True, exist_ok=True)
    # run.sh calls `python` and `geonode-factory`: use the ones next to this interpreter.
    env = dict(os.environ, PATH=f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}")
    failed = 0
    for folder, entry, expect in CASES:
        n = int(folder[1:3])
        if (only and n not in only) or (folder in ONLINE and not a.online):
            continue
        cmd = ["bash", entry] if entry.endswith(".sh") else [sys.executable, entry]
        t = time.monotonic()
        try:
            p = subprocess.run(
                cmd,
                cwd=HERE / folder,
                env=env,
                capture_output=True,
                text=True,
                timeout=3600 if folder in ONLINE else 300,
            )
            out, code = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            out, code = f"{e.stdout or ''}{e.stderr or ''}\nTIMEOUT", -1
        (logs / f"{folder}.txt").write_text(out)
        missing = [s for s in expect if s not in out]
        ok = code == 0 and not missing
        failed += not ok
        print(
            f"{'PASS' if ok else 'FAIL'}  case {n:2}  {folder:22} {time.monotonic() - t:5.1f} s"
            + ("" if ok else f"   exit {code}; missing {missing}; see logs/run_all/{folder}.txt")
        )
    print(f"\n{'all checks pass' if not failed else f'{failed} case(s) failed'}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
