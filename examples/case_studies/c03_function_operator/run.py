"""Case 3: publish an existing Python function as an operator (skill) on a node.

Input : a JSON array of 3-month Oceanic Nino Index values (degrees C)
Output: a JSON array of ENSO phases
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import DATA, client, factory_node, free_port, node_key, serve  # noqa: E402
from geonexus.geomcp import GeoMCPClientError  # noqa: E402
from geonexus.node_factory import callable_resource  # noqa: E402


# 1. The function you already have. Type hints become the input and output JSON Schemas.
def enso_phase(oni: list[float], threshold: float = 0.5) -> list[str]:
    """ENSO phase per 3-month ONI value (deg C): El Nino at or above +threshold, La Nina at or below -threshold."""
    return ["El Nino" if v >= threshold else "La Nina" if v <= -threshold else "neutral" for v in oni]


# 2. Wrap it. Licence, release and source are facts you state; the SDK never infers them.
spec, handlers = callable_resource(
    enso_phase, "skill.enso-phase", kind="skill",
    license="Apache-2.0", version="1.0.0", provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK", visibility="public",
)
print("input schema :", spec.input_schema)
print("output schema:", spec.output_schema)

# 3. Serve it and call it like any remote client.
port = free_port()
node = factory_node("enso-operators", "ENSO operators", [spec], handlers, port=port)
oni = {(int(r["year"]), int(r["month"])): r["oni_c"] for r in csv.DictReader((DATA / "nino34_ersst_v5_1950_2025.csv").open())}
years = list(range(2015, 2026))
ond = [float(oni[(y, 11)]) for y in years]              # the value centred on November = Oct-Nov-Dec

with serve(node.create_app(), port) as url, client(url, node_key()) as c:
    tool = next(s for s in c.capabilities()["skills"] if s["name"] == "resource.skill.enso-phase")
    print("tool:", tool["name"])
    phases = c.execute("resource.skill.enso-phase", params={"oni": ond})["outputs"]["result"]
    for y, v, p in zip(years, ond, phases):
        print(f"  OND {y}: {v:+.2f}  {p}")

    try:                                                  # input that breaks the contract
        c.execute("resource.skill.enso-phase", params={"oni": ["strong"]})
    except GeoMCPClientError as e:
        print("bad input   :", e)

    # 4. The node fingerprints the code it was built with. Change it while running and calls stop.
    enso_phase.__code__ = (lambda oni, threshold=0.5: ["neutral"] * len(oni)).__code__
    try:
        c.execute("resource.skill.enso-phase", params={"oni": ond})
    except GeoMCPClientError as e:
        print("code changed:", e)
