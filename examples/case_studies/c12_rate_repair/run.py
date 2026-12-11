"""Case 12: from not_ready to a grade. Rate a draft node offline, fix what the rating names, rate again.

Input : the folder of case 2 (a GeoJSON and a CSV), scanned into a draft inventory
Output: out/draft/ and out/complete/ with announcement.json, assessment.json and remediation/TASKS.md;
        out/samples/ with a tool contract checked against real samples
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, load_case, out_dir  # noqa: E402

OUT = out_dir(__file__)
BIN = Path(sys.executable).parent
C02 = Path(__file__).resolve().parent.parent / "c02_folder_to_node"


def sh(*args):
    return subprocess.run(
        [str(BIN / args[0]), *args[1:]], check=True, capture_output=True, text=True
    ).stdout


def rate(inventory: Path, name: str):
    target = OUT / name
    shutil.rmtree(target, ignore_errors=True)
    sh("geonode-factory", "inspect", str(inventory), "--output", str(target))
    a = json.loads((target / "assessment.json").read_text())
    print(f"[{name}] node: {a['node']['score']:.1f} {a['node']['grade']}")
    for r in a["resources"]:
        g = r["rating"]
        dims = ", ".join(
            f"{k} {v['score'] if v['score'] is not None else '-'}"
            for k, v in g["dimensions"].items()
        )
        print(f"  {r['id']:46} {g['score']:6.2f} {g['grade']:9} ({dims})")
        for b in g.get("blockers", []):
            print(f"      blocker: {b}")
    tasks = [
        line[3:]
        for line in (target / "remediation" / "TASKS.md").read_text().splitlines()
        if line.startswith("## ")
    ]
    print("  tasks:", tasks)
    return a


# 1. The draft exactly as the scanner wrote it.
folder = OUT / "kenya-2020"
shutil.rmtree(folder, ignore_errors=True)
shutil.rmtree(OUT / "node", ignore_errors=True)
folder.mkdir(parents=True)
for f in ("kenya_counties.geojson", "kenya_county_population_2020.csv"):
    shutil.copy(DATA / f, folder)
sh(
    "geonode-factory",
    "init",
    str(folder),
    "--node-id",
    "ke-admin-2020",
    "--name",
    "Kenya counties 2020",
    "--operator",
    "GeoNexus case studies",
    "--endpoint",
    "http://127.0.0.1:9841",
    "--include-local-compute",
    "--output",
    str(OUT / "node"),
)
rate(OUT / "node" / "inventory.json", "draft")

# 2. The owner's facts (case 2's complete_inventory.py), a new revision, and documentation.
inv_path = OUT / "node" / "inventory.json"
subprocess.run(
    [sys.executable, str(C02 / "complete_inventory.py"), str(inv_path)],
    check=True,
    capture_output=True,
)
inv = json.loads(inv_path.read_text())
inv["revision"] = 2
inv["node"]["jurisdictions"] = ["KE"]
for r in inv["resources"]:
    if r["kind"] == "data":
        r["publication"].update(
            stage="stable",
            documentation="https://github.com/muyang/GeoNexus-SDK/tree/main/examples/case_studies",
            reproducible_example="examples/case_studies/c02_folder_to_node/run.sh",
        )
inv_path.write_text(json.dumps(inv, indent=2))
rate(inv_path, "complete")

# 3. Before an inspector probes a tool, check your own samples against its contract.
c08 = load_case("c08_season_2023")
sample_in = {"year": 2023, "season": "OND"}
sample_out = c08.season_report(sample_in, None)
samples = OUT / "samples"
shutil.rmtree(samples, ignore_errors=True)
samples.mkdir()
spec = next(r for r in c08.resources if r.resource_id == "skill.rain-season")
(samples / "binding.json").write_text(
    json.dumps(
        {
            "tool": "resource.skill.rain-season",
            "input_schema": spec.input_schema,
            "output_schema": spec.output_schema,
        }
    )
)
(samples / "in.json").write_text(json.dumps(sample_in))
(samples / "out.json").write_text(json.dumps(sample_out))
(samples / "bad_in.json").write_text(json.dumps({"year": 2025, "season": "OND"}))
for name in ("in.json", "bad_in.json"):
    p = subprocess.run(
        [
            str(BIN / "geonode-repair"),
            "check",
            str(samples / "binding.json"),
            "--input-sample",
            str(samples / name),
            "--output-sample",
            str(samples / "out.json"),
        ],
        capture_output=True,
        text=True,
    )
    res = json.loads(p.stdout)
    print(
        f"geonode-repair check {name}: exit {p.returncode}, all_samples_valid={res['all_samples_valid']}"
    )
