"""Call the case 2 node from Python, including the three errors every client must handle."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import client  # noqa: E402

from geonexus.geomcp import GeoMCPClientError  # noqa: E402

endpoint = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:9841"
key = os.environ["GEONEXUS_NODE_API_KEY"]

with client(endpoint, key) as c:
    cards = c.describe(geocards=["data.kenya-county-population-2020"])["geocards"]
    card = cards[0]
    print(
        "card:",
        card["id"],
        "| licence:",
        card["license"],
        "| columns:",
        card["x-geonexus"]["columns"],
    )

    table = c.execute("resource.data.kenya-county-population-2020")["outputs"]
    rows = table["data"]["rows"]  # CSV values arrive as strings
    top = sorted(rows, key=lambda r: -int(r["population_2020"]))[:3]
    print(
        "rows:",
        len(rows),
        "| sha256:",
        table["sha256"][:12],
        "| largest:",
        [(r["county"], int(r["population_2020"])) for r in top],
    )
    total = sum(int(r["population_2020"]) for r in rows)
    print(f"Kenya total 2020: {total:,}")

    for label, call in {
        "unknown tool": lambda: c.execute("resource.data.no-such-thing"),
        "unexpected argument": lambda: c.execute(
            "resource.data.kenya-counties", params={"county": "Nairobi"}
        ),
    }.items():
        try:
            call()
        except GeoMCPClientError as e:
            print(f"{label}: code {e.code}: {e.message}")

with client(endpoint, "wrong-key") as c:
    try:
        c.capabilities()
    except GeoMCPClientError as e:
        print("wrong key:", e)
