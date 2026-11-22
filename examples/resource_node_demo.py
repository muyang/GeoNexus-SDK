"""Live loopback nodes + upstream model, with explicitly synthetic research data.

No third-party node is contacted or approved. Reference principals illustrate
the host-authenticated boundaries; they are not real RuoYi accounts.
"""

import argparse
import hashlib
import json
import secrets
import socket
import threading
import time
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request

from geonexus.admission import (
    AccessContext,
    AdmissionService,
    Evidence,
    NodeDeclaration,
    Principal,
    RatingPolicy,
)
from geonexus.admission.models import utcnow
from geonexus.geomcp import GeoMCPClient
from geonexus.node_factory import FactoryNode, Inventory, ResourceSpec, callable_resource
from geonexus.node_factory.execution import GovernedExecutor
from geonexus.node_factory.project import generate_project
from geonexus.node_factory.verification import NodeVerifier
from geonexus.remediation.journal import RepairJournal


class Hosted:
    def __init__(self, builder):
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen(128)
        self.url = "http://127.0.0.1:" + str(self.socket.getsockname()[1])
        self.server = uvicorn.Server(uvicorn.Config(builder(self.url), log_level="error"))
        self.thread = threading.Thread(
            target=self.server.run, kwargs={"sockets": [self.socket]}, daemon=True
        )

    def __enter__(self):
        self.thread.start()
        until = time.monotonic() + 10
        while not self.server.started:
            if not self.thread.is_alive() or time.monotonic() > until:
                raise RuntimeError("Demo server did not start")
            time.sleep(0.02)
        return self

    def __exit__(self, *args):
        self.server.should_exit = True
        self.thread.join(10)
        self.socket.close()
        if self.thread.is_alive():
            raise RuntimeError("Demo server did not stop")


def run(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    data_dir = output / "source"
    data_dir.mkdir()
    (data_dir / "population.csv").write_text(
        "district,population,flooded\na,100,1\nb,250,1\nc,900,0\n"
    )
    (data_dir / "SYNTHETIC.txt").write_text(
        "Synthetic fixtures only; no actual flood or population claims."
    )
    key_a, key_b, upstream_key = (
        secrets.token_urlsafe(24),
        secrets.token_urlsafe(24),
        secrets.token_urlsafe(24),
    )
    owner = Principal(subject="demo-provider", scopes={"nodes:submit"})
    reviewer = Principal(subject="demo-reviewer", scopes={"nodes:review"})
    inspector = Principal(subject="demo-inspector", scopes={"nodes:review", "observations:write"})
    policy = RatingPolicy(
        version="readiness-v2", require_execution_verified=True, trusted_issuers={inspector.subject}
    )
    service = AdmissionService(output / "admission.sqlite3", policy)
    journal = RepairJournal(output / "remediation.sqlite3", service)
    node_a, node_b = None, None
    common = {
        "version": "1.0.0",
        "provider": "SDK synthetic example",
        "source": "urn:example:synthetic",
        "visibility": "public",
        "license": "Apache-2.0",
    }

    def flooded(rows: list[dict]) -> list[dict]:
        """Filter synthetic flagged records; this is not a flood delineation algorithm."""
        return [r for r in rows if r["flooded"] == "1"]

    def build_a(url, missing=False, revision=1):
        nonlocal node_a
        spec, handlers = callable_resource(
            flooded, "skill.flagged", **{**common, "license": None if missing else "Apache-2.0"}
        )
        inv = Inventory(
            node=NodeDeclaration(
                node_id="demo-data", name="Demo Data Node", operator="SDK example", endpoint=url
            ),
            revision=revision,
            resource_root=str(data_dir),
            resources=[
                ResourceSpec(
                    resource_id="data.population",
                    kind="data",
                    adapter="csv",
                    path="population.csv",
                    name="Synthetic population table",
                    description="Synthetic fixture - not a real population estimate",
                    **common,
                ),
                spec,
                ResourceSpec(
                    resource_id="compute.local",
                    kind="compute",
                    adapter="local-compute",
                    name="Local CPU",
                    description="Read-only local capacity inspection; not independent verification",
                    **common,
                ),
            ],
        )
        node_a = FactoryNode(inv, api_key=key_a, handlers=handlers)
        return node_a.create_app()

    def client_factory(node):
        return GeoMCPClient(
            node.endpoint,
            api_key=key_a if node.node_id == "demo-data" else key_b,
            client=httpx.Client(base_url=node.endpoint, timeout=10, trust_env=False),
        )

    # First generate and diagnose an intentionally incomplete resource declaration.
    with Hosted(lambda url: build_a(url, missing=True)):
        old = node_a.announcement()
        service.submit(old, owner)
        issue = next(
            i
            for i in journal.refresh("demo-data", reviewer)
            if i["finding"]["code"] == "license_unknown"
        )
        denied = False
        try:
            service.review(
                "demo-data",
                old.digest,
                reviewer,
                subject="resource",
                resource_id="skill.flagged",
                decision="approved",
                note="Should be refused",
            )
        except ValueError:
            denied = True
        assert denied

    upstream = FastAPI()
    calls = []

    @upstream.post("/evaluate")
    async def evaluate(request: Request):
        if request.headers.get("X-API-Key") != upstream_key:
            from starlette.responses import JSONResponse

            return JSONResponse({"error": "unauthorized"}, status_code=401)
        payload = await request.json()
        calls.append(len(payload["rows"]))
        return {"total": sum(float(row["population"]) for row in payload["rows"])}

    def build_b(url, upstream_url):
        nonlocal node_b
        inv = Inventory(
            node=NodeDeclaration(
                node_id="demo-model",
                name="Demo Model Gateway",
                operator="SDK example",
                endpoint=url,
            ),
            resource_root=str(data_dir),
            allowed_http_endpoints=[upstream_url + "/evaluate"],
            resources=[
                ResourceSpec(
                    resource_id="model.exposure",
                    kind="model",
                    adapter="http-json",
                    endpoint=upstream_url + "/evaluate",
                    credential_ref="demo-upstream",
                    name="Synthetic exposure aggregation model",
                    description="Deterministic synthetic aggregation, not a trained or scientifically validated flood model",
                    input_schema={
                        "type": "object",
                        "required": ["rows"],
                        "properties": {"rows": {"type": "array", "items": {"type": "object"}}},
                        "additionalProperties": False,
                    },
                    output_schema={
                        "type": "object",
                        "required": ["total"],
                        "properties": {"total": {"type": "number", "minimum": 0}},
                        "additionalProperties": False,
                    },
                    **common,
                )
            ],
        )
        node_b = FactoryNode(
            inv,
            api_key=key_b,
            credentials=lambda ref: upstream_key if ref == "demo-upstream" else None,
        )
        return node_b.create_app()

    with ExitStack() as stack:
        upstream_host = stack.enter_context(Hosted(lambda url: upstream))
        stack.enter_context(Hosted(lambda url: build_a(url, revision=2)))
        stack.enter_context(Hosted(lambda url: build_b(url, upstream_host.url)))
        a, b = node_a.announcement(), node_b.announcement()
        service.submit(a, owner)
        service.submit(b, owner)
        generate_project(node_a.inventory, output / "generated-node")
        verifier = NodeVerifier(service, inspector, client_factory, max_probes=3)
        proof_a = verifier.run(
            "demo-data",
            {
                "data.population": {},
                "skill.flagged": {"rows": [{"population": "1", "flooded": "1"}]},
            },
            authorized=True,
        )
        proof_b = verifier.run(
            "demo-model", {"model.exposure": {"rows": [{"population": "1"}]}}, authorized=True
        )
        assert all(v["passed"] for proof in [proof_a, proof_b] for v in proof["probes"].values())
        # Only the example's own source license is checked; this is not external legal verification.
        r = next(r for r in a.resources if r.resource_id == "skill.flagged")
        now = utcnow()
        service.observe(
            "demo-data",
            Evidence(
                subject_digest=r.digest,
                check="license_verified",
                outcome="pass",
                issuer=inspector.subject,
                observed_at=now,
                expires_at=now + timedelta(minutes=5),
                reference="urn:demo:own-fixture-license:"
                + hashlib.sha256(
                    (Path(__file__).resolve().parents[1] / "LICENSE").read_bytes()
                ).hexdigest(),
            ),
            inspector,
        )
        journal.close(
            "demo-data",
            issue["issue_id"],
            reviewer,
            note="Own synthetic fixture license supplied and independently checked in reference demo",
        )
        for declaration in [a, b]:
            service.review(
                declaration.node.node_id,
                declaration.digest,
                reviewer,
                decision="approved",
                note="Explicit reference-demo review",
            )
            for resource in declaration.resources:
                if resource.binding:
                    service.review(
                        declaration.node.node_id,
                        declaration.digest,
                        reviewer,
                        subject="resource",
                        resource_id=resource.resource_id,
                        decision="approved",
                        note="Scoped contract/execution checks passed; scientific validation unknown",
                    )

        def step(sid, node, rid, params):
            return {
                "id": sid,
                "node_id": node.node.node_id,
                "resource_id": rid,
                "manifest_digest": node.digest,
                "params": params,
            }

        steps = [
            step("read", a, "data.population", {}),
            step(
                "filter", a, "skill.flagged", {"rows": {"$step": "read", "path": ["data", "rows"]}}
            ),
            step(
                "aggregate", b, "model.exposure", {"rows": {"$step": "filter", "path": ["result"]}}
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
            client_factory=client_factory,
            max_calls=3,
        )
        result = executor.run(
            steps,
            synthetic=True,
            accept=lambda resource, out: (
                resource.resource_id != "model.exposure" or out.get("total") == 350
            ),
        )
        assert result["outputs"]["aggregate"]["total"] == 350
        (output / "result.json").write_text(json.dumps(result, indent=2))
        # Live protocol compatibility over the existing official MCP adapter.
        mcp_host = stack.enter_context(Hosted(lambda url: node_b.create_mcp_app()))

        def unpack(response):
            if "text/event-stream" not in response.headers.get("content-type", ""):
                return response.json()
            return next(
                json.loads(line[6:])
                for line in response.text.splitlines()
                if line.startswith("data: ")
            )

        with httpx.Client(base_url=mcp_host.url, trust_env=False, timeout=10) as http:
            init = http.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "factory-demo", "version": "1"},
                    },
                },
                headers={"Accept": "application/json, text/event-stream"},
            )
            initial = unpack(init)
            headers = {
                "Accept": "application/json, text/event-stream",
                "X-API-Key": key_b,
                "MCP-Protocol-Version": initial["result"]["protocolVersion"],
            }
            if init.headers.get("Mcp-Session-Id"):
                headers["Mcp-Session-Id"] = init.headers["Mcp-Session-Id"]
            http.post(
                "/mcp",
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                headers=headers,
            )
            tools = unpack(
                http.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                    headers=headers,
                )
            )
            assert "geo_execute" in {t["name"] for t in tools["result"]["tools"]}
            call = unpack(
                http.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "geo_execute",
                            "arguments": {
                                "skill": "resource.model.exposure",
                                "geocards": ["model.exposure"],
                                "params": {"rows": [{"population": "100"}, {"population": "250"}]},
                            },
                        },
                    },
                    headers=headers,
                )
            )
            execution = json.loads(call["result"]["content"][0]["text"])
            assert execution["status"] == "ok" and execution["outputs"]["total"] == 350
        service.review(
            "demo-model",
            b.digest,
            reviewer,
            subject="resource",
            resource_id="model.exposure",
            decision="revoked",
            note="Test revocation",
        )
        revoked = False
        try:
            executor.run(steps, synthetic=True)
        except PermissionError:
            revoked = True
        assert revoked
        report = {
            "synthetic": True,
            "identity_mode": "reference principals, not real RuoYi accounts",
            "actual_loopback_http": True,
            "data_to_operator_to_http_model": True,
            "result_total": 350,
            "official_mcp_initialize_and_tools_list": True,
            "official_mcp_authenticated_tools_call": True,
            "unknown_license_approval_blocked": denied,
            "remediation_issue_closed": True,
            "revoked_resource_execution_blocked": revoked,
            "scientific_validation": "unknown",
            "compute_verification": "unknown",
            "upstream_model_calls": len(calls),
            "live_services_stopped_after_demo": True,
        }
        (output / "assessment.json").write_text(
            json.dumps(service.assessment_document("demo-data", reviewer), indent=2)
        )
    (output / "demo-report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().output), indent=2))
