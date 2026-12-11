"""Case 15: a two-node workflow. ENSO index on one node, outlook model and brief on another, one recipe.

Input : recipe.yaml with {"year": 2023} (or 2025); two approved nodes in a registry
Output: the outlook, a Markdown brief and a result manifest naming every node, card and digest
"""

import json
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
    AccessContext,
    AdmissionService,
    Principal,
    RatingPolicy,
)
from geonexus.node_factory import ResourceSpec  # noqa: E402
from geonexus.node_factory.execution import GovernedExecutor  # noqa: E402
from geonexus.node_factory.verification import NodeVerifier  # noqa: E402
from geonexus.recipe import RecipeParamError, load_recipe, materialize  # noqa: E402

OUT = out_dir(__file__)
c06, c07, c10 = (
    load_case("c06_outlook_model"),
    load_case("c07_agent_brief"),
    load_case("c10_nino34"),
)
ONI = {
    (int(r["year"]), int(r["month"])): float(r["oni_c"])
    for r in __import__("csv").DictReader(c10.CSV.open())
    if r["oni_c"]
}


def oni_season(params, context):
    month = c10.SEASON.index(params["season"]) + 1
    return {
        "year": params["year"],
        "season": params["season"],
        "oni_c": ONI[(params["year"], month)],
    }


oni_spec = ResourceSpec(
    resource_id="skill.oni-season",
    kind="skill",
    adapter="python",
    handler="oni_season",
    name="ONI for one 3-month season",
    description="Oceanic Nino Index (deg C, ERSST v5, 1991-2020 base) for a season and year.",
    license="Apache-2.0",
    version="1.0.0",
    provider="GeoNexus case studies",
    source="https://github.com/muyang/GeoNexus-SDK",
    visibility="public",
    input_schema={
        "type": "object",
        "required": ["year", "season"],
        "additionalProperties": False,
        "properties": {
            "year": {"type": "integer", "minimum": 1950, "maximum": 2025},
            "season": {"enum": c10.SEASON},
        },
    },
    output_schema={
        "type": "object",
        "required": ["oni_c"],
        "properties": {"oni_c": {"type": "number", "minimum": -5, "maximum": 5}},
    },
)

# Platform roles (case 13): the owner announces, an inspector probes, a reviewer approves.
owner = Principal(subject="node-owner", scopes={"nodes:submit"})
inspector = Principal(subject="platform-inspector", scopes={"nodes:review", "observations:write"})
reviewer = Principal(subject="platform-reviewer", scopes={"nodes:review"})
db = OUT / "admission.sqlite3"
db.unlink(missing_ok=True)
service = AdmissionService(
    db,
    RatingPolicy(
        version="readiness-v2", require_execution_verified=True, trusted_issuers={inspector.subject}
    ),
)


def admit(node, samples):
    """Announce, probe with samples, then approve the node and each resource (case 13 in five lines)."""
    a = node.announcement(ttl_seconds=3600)
    service.submit(a, owner)
    NodeVerifier(service, inspector, lambda n: client(n.endpoint, node_key()), max_probes=10).run(
        a.node.node_id, samples, authorized=True
    )
    service.review(a.node.node_id, a.digest, reviewer, decision="approved", note="probes pass")
    for rid in samples:
        service.review(
            a.node.node_id,
            a.digest,
            reviewer,
            subject="resource",
            resource_id=rid,
            decision="approved",
            note="sample meets contract",
        )
    return a


def to_steps(plan, announcements):
    """Turn a materialised recipe into executor steps: find the approved node of each card, wire step outputs."""
    where = {r.resource_id: a for a in announcements for r in a.resources}
    whole = {("s2", "outlook")}  # the model returns the outlook object itself, not a field of it
    steps = []
    for tid in plan.graph.topological_order():
        task, sid = plan.graph.task(tid), tid.split(":")[1]
        params = dict(task.spec["params"])
        for name, io in task.inputs.items():
            if io.kind == "task_output":
                params[name] = {
                    "$step": io.from_task,
                    "path": [] if (io.from_task, io.field) in whole else [io.field],
                }
        a = where[task.spec["uses"]]
        steps.append(
            {
                "id": sid,
                "node_id": a.node.node_id,
                "manifest_digest": a.digest,
                "resource_id": task.spec["uses"],
                "params": params,
            }
        )
    return steps


recipe = load_recipe(Path(__file__).with_name("recipe.yaml"))
for bad in ({"year": 2026}, {"year": 2023, "region": "Nairobi"}):
    try:
        materialize(recipe, bad, run_id="check")
    except RecipeParamError as e:
        print(f"plan {bad}: refused - {e.code}: {e}")

pa, pb = free_port(), free_port()
enso = factory_node(
    "enso", "ENSO index", [c10.resources[0], oni_spec], {"oni_season": oni_season}, port=pa
)
outlook = factory_node(
    "ke-outlook",
    "Kenya outlook services",
    [c06.resources[0], c07.spec],
    {"outlook": lambda p, ctx: c06.predict(**p), "brief": c07.brief},
    port=pb,
)
with serve(enso.create_app(), pa), serve(outlook.create_app(), pb):
    anns = [
        admit(
            enso, {"skill.oni-season": {"year": 2023, "season": "JAS"}, "data.nino34-monthly": {}}
        ),
        admit(
            outlook,
            {
                "model.outlook-inproc": {"oni_jas": 1.32},
                "skill.outlook-brief": {
                    "region": "test",
                    "year": 2023,
                    "oni_jas": 1.32,
                    "outlook": c06.predict(1.32),
                },
            },
        ),
    ]
    allowed = AccessContext(
        access_allowed=True,
        user_authorized=True,
        budget_available=True,
        sovereignty_allowed=True,
        contract_satisfied=True,
    )
    executor = GovernedExecutor(
        service,
        reviewer=reviewer,
        context_provider=lambda n, r: allowed,
        client_factory=lambda n: client(n.endpoint, node_key()),
        max_calls=5,
    )
    for year in (2023, 2025):
        plan = materialize(recipe, {"year": year}, run_id=f"run-{year}")
        steps = to_steps(plan, anns)
        result = executor.run(
            steps,
            synthetic=False,
            accept=lambda r, out: (
                r.resource_id != "skill.outlook-brief"
                or out["confidence"] in {"low", "medium", "high"}
            ),
        )
        o = result["outputs"]
        print(
            f"\n{plan.recipe_id} year={year}: ONI(JAS) {o['s1']['oni_c']:+.2f} -> {o['s2']['expected_mm']} mm, "
            f"{o['s2']['percent_of_normal']}% of normal, confidence {o['s3']['confidence']}"
        )
        for s in result["result_manifest"]["provenance"]["steps"]:
            print(
                f"  {s['step']} on {s['node_id']:11} {s['card_id']:22} manifest {s['manifest_digest'][:10]} output {s['output_digest'][:10]}"
            )
        (OUT / f"result_{year}.json").write_text(json.dumps(result, indent=2, default=str))
        (OUT / f"brief_{year}.md").write_text(o["s3"]["markdown"] + "\n")

    # Governance holds at run time: revoke the model and the same plan stops before calling it.
    b = anns[1]
    service.review(
        b.node.node_id,
        b.digest,
        reviewer,
        subject="resource",
        resource_id="model.outlook-inproc",
        decision="revoked",
        note="model under re-evaluation",
    )
    try:
        executor.run(steps, synthetic=False)
    except PermissionError as e:
        print("\nafter revoking the model:", e)
print("wrote", OUT / "result_2023.json", "and brief_2023.md, brief_2025.md")
