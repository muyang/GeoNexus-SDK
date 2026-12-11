"""Case 6: one trained model published twice: in the node's process, and behind an HTTP service.

Input : {"oni_jas": <deg C>}
Output: expected Oct-Dec rainfall (mm), 80% interval, percent of normal, tercile probabilities
"""

import csv
import os
import secrets
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import upstream  # noqa: E402
from common import DATA, client, factory_node, free_port, node_key, serve  # noqa: E402
from outlook import INPUT, MODEL, OUTPUT, predict  # noqa: E402

from geonexus.geomcp import GeoMCPClientError  # noqa: E402
from geonexus.node_factory import ResourceSpec  # noqa: E402

FACTS = dict(
    license="Apache-2.0",
    version=MODEL["version"],
    provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK",
    visibility="public",
    metadata={
        "spatial": {"bbox": [37.5, -3.5, 40.5, 0.5], "crs": "EPSG:4326"},
        "temporal": {"start": "1981-01-01T00:00:00Z", "end": "2024-12-31T23:59:59Z"},
        "tags": ["seasonal-outlook", "enso", "kenya"],
    },
)
DESCRIPTION = (
    f"Linear model of {MODEL['target']} on {MODEL['predictor']}; trained {MODEL['trained_on']}; "
    f"leave-one-out r = {MODEL['skill']['r_leave_one_out']}."
)

# The upstream service and its own key (not the node key). The node only learns where to find it.
up_port, up_key = free_port(), secrets.token_urlsafe(24)
os.environ["OUTLOOK_UPSTREAM_KEY"] = up_key
up_url = f"http://127.0.0.1:{up_port}/predict"
resources = [
    ResourceSpec(
        resource_id="model.outlook-inproc",
        kind="model",
        adapter="python",
        handler="outlook",
        name="Short-rains outlook (in process)",
        description=DESCRIPTION,
        input_schema=INPUT,
        output_schema=OUTPUT,
        **FACTS,
    ),
    ResourceSpec(
        resource_id="model.outlook-http",
        kind="model",
        adapter="http-json",
        endpoint=up_url,
        credential_ref="outlook-upstream",
        name="Short-rains outlook (HTTP service)",
        description=DESCRIPTION,
        input_schema=INPUT,
        output_schema=OUTPUT,
        **FACTS,
    ),
]


def credentials(
    ref,
):  # resolved when called, from the environment or a secret store; never in the inventory
    return os.environ.get("OUTLOOK_UPSTREAM_KEY") if ref == "outlook-upstream" else None


oni = {
    (int(r["year"]), int(r["month"])): r["oni_c"]
    for r in csv.DictReader((DATA / "nino34_ersst_v5_1950_2025.csv").open())
}
rain = {
    (int(r["year"]), int(r["month"])): float(r["rain_mm"])
    for r in csv.DictReader((DATA / "chirps_eastern_kenya_monthly_1981_2024.csv").open())
}

if __name__ == "__main__":
    print(
        f"model {MODEL['version']}: OND = {MODEL['intercept_mm']} + {MODEL['slope_mm_per_c']} x ONI(JAS); "
        f"r(LOO) = {MODEL['skill']['r_leave_one_out']}"
    )
    try:  # an endpoint that is not allowlisted never gets into a node
        factory_node("x", "x", resources, port=1)
    except ValueError as e:
        msg = "HTTP execution endpoint is not explicitly allowlisted"
        print("refused at build time:", msg if msg in str(e) else e)

    up = upstream.server(up_port, up_key)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    port = free_port()
    node = factory_node(
        "ke-outlook",
        "Kenya short-rains outlook",
        resources,
        {"outlook": lambda p, ctx: predict(**p)},
        port=port,
        allowed_http_endpoints=[up_url],
        credentials=credentials,
        timeout_seconds=10,
    )
    with serve(node.create_app(), port) as url, client(url, node_key()) as c:
        for year in (1997, 2010, 2023, 2025):
            x = float(oni[(year, 8)])
            a = c.execute("resource.model.outlook-inproc", params={"oni_jas": x})["outputs"]
            b = c.execute("resource.model.outlook-http", params={"oni_jas": x})["outputs"]
            assert a == b, (a, b)
            seen = sum(rain[(year, m)] for m in (10, 11, 12)) if (year, 12) in rain else None
            print(
                f"OND {year}: ONI(JAS) {x:+.2f} -> {a['expected_mm']} mm {a['interval_80_mm']}, "
                f"{a['percent_of_normal']}% of normal, P(above) {a['tercile_probability']['above']}"
                + (f"; observed {seen:.0f} mm" if seen else "; not yet in the bundled series")
            )
        try:
            c.execute("resource.model.outlook-inproc", params={"oni_jas": 7})
        except GeoMCPClientError as e:
            print("ONI 7 C:", e)
        os.environ["OUTLOOK_UPSTREAM_KEY"] = "rotated-upstream-key-not-yet-deployed"
        try:
            c.execute("resource.model.outlook-http", params={"oni_jas": 0.0})
        except GeoMCPClientError as e:
            print("upstream refuses the old key:", e)
    up.shutdown()
