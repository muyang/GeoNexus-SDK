"""Case 13: probe, review and announce. The whole admission path on one machine.

Input : a node with a data card, an operator and a model (cases 6 and 8), and a reference registry
Output: a receipt, probe evidence, separate approvals, an admitted catalogue, a renewal and a new revision
"""

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import (  # noqa: E402
    client,
    factory_node,
    free_port,
    load_case,
    node_key,
    out_dir,
    serve,
)

from geonexus.admission import (  # noqa: E402
    AdmissionService,
    Principal,
    RatingPolicy,
    create_admission_app,
)
from geonexus.node_factory.verification import NodeVerifier  # noqa: E402

OUT = out_dir(__file__)
c06, c08 = load_case("c06_outlook_model"), load_case("c08_season_2023")
resources = [
    *c08.resources,
    c06.resources[0],
]  # rainfall data card, season operator, in-process outlook model
handlers = {"season_report": c08.season_report, "outlook": lambda p, ctx: c06.predict(**p)}

# Three roles, three people. The Platform authenticates them; here API keys stand in for accounts.
owner = Principal(
    subject="node-owner", scopes={"nodes:submit", "nodes:review"}
)  # even with review rights
inspector = Principal(subject="platform-inspector", scopes={"nodes:review", "observations:write"})
reviewer = Principal(subject="platform-reviewer", scopes={"nodes:review"})
owner_key = secrets.token_urlsafe(24)
policy = RatingPolicy(
    version="readiness-v2", require_execution_verified=True, trusted_issuers={inspector.subject}
)
db = OUT / "admission.sqlite3"
db.unlink(missing_ok=True)
service = AdmissionService(db, policy)
registry = create_admission_app(
    service, lambda request: owner if request.headers.get("X-API-Key") == owner_key else None
)


def show(label):
    s = service.status("ke-climate")
    print(f"{label:34} node={s['node']:9} resources={sorted(set(s['resources'].values()))}")


def catalog():
    items = service.admitted_catalog()["items"]
    print(
        f"   admitted catalogue: {len(items)} items",
        [(i["geocard"]["id"], i["rating"]["grade"], i["state"]["executable"]) for i in items],
    )


def attempt(label, fn):
    try:
        fn()
        print(f"{label}: done")
    except (PermissionError, ValueError) as e:
        print(f"{label}: refused - {e}")


node_port, reg_port = free_port(), free_port()
node = factory_node("ke-climate", "Kenya climate services", resources, handlers, port=node_port)
with serve(node.create_app(), node_port) as url, serve(registry, reg_port) as registry_url:
    # 1. Announce: the cards and contracts travel; data, code and keys do not.
    receipt = node.node.announce(
        registry_url, node.announcement(ttl_seconds=3600), api_key=owner_key
    )
    print(
        "receipt:",
        receipt["node_id"],
        receipt["manifest_digest"][:12],
        "| node",
        receipt["status"]["node"],
    )
    show("1. announced")
    digest = receipt["manifest_digest"]
    attempt(
        "2. reviewer approves before any probe",
        lambda: service.review(
            "ke-climate", digest, reviewer, decision="approved", note="looks fine"
        ),
    )

    # 3. An inspector who is not the owner calls the live node with the owner's sample inputs.
    def probe_client(n):
        return client(n.endpoint, node_key())

    samples = {
        "data.chirps-eastern-kenya-monthly": {},
        "skill.rain-season": {"year": 2023, "season": "OND"},
        "model.outlook-inproc": {"oni_jas": 1.32},
    }
    proof = NodeVerifier(service, inspector, probe_client, max_probes=10).run(
        "ke-climate", samples, authorized=True
    )
    print(
        "3. probes: health",
        proof["health"]["outcome"],
        {r: p["passed"] for r, p in proof["probes"].items()},
        "| approval:",
        proof["approval"],
    )

    attempt(
        "4. owner approves own node",
        lambda: service.review("ke-climate", digest, owner, decision="approved", note="mine"),
    )
    service.review(
        "ke-climate",
        digest,
        reviewer,
        decision="approved",
        note="Probes pass; endpoint and contracts checked",
    )
    show("5a. node approved")
    for r in samples:
        service.review(
            "ke-climate",
            digest,
            reviewer,
            subject="resource",
            resource_id=r,
            decision="approved",
            note="Sample run meets its contract; scientific validity not assessed",
        )
    show("5b. each resource approved")
    catalog()

    # 6. Renewal: same revision, new timestamps. The digest is unchanged, so approvals stand.
    again = node.node.announce(registry_url, node.announcement(ttl_seconds=3600), api_key=owner_key)
    print("6. renewed, same digest:", again["manifest_digest"] == digest)
    show("   after renewal")

# 7. A changed description without a new revision is refused; with revision 2 it is accepted and pending.
changed = [
    r.model_copy(update={"description": r.description + " Updated 2026-12."})
    if r.resource_id == "skill.rain-season"
    else r
    for r in resources
]
for revision in (1, 2):
    reg2 = free_port()
    node2 = factory_node(
        "ke-climate", "Kenya climate services", changed, handlers, port=node_port, revision=revision
    )
    with serve(registry, reg2) as registry_url:
        try:
            r = node2.node.announce(
                registry_url, node2.announcement(ttl_seconds=3600), api_key=owner_key
            )
            print(f"7. revision {revision}: accepted, new digest {r['manifest_digest'] != digest}")
        except ValueError as e:
            print(f"7. revision {revision}: refused - {e}")
show("   after revision 2")
catalog()
