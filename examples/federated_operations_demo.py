"""Runnable governance demo. Synthetic GeoJSON, real local HTTP, no science claim."""

from __future__ import annotations

import argparse
import json
import secrets
from datetime import timedelta
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from geonexus.admission import NodeAnnouncement, NodeDeclaration, Principal, ResourceDeclaration
from geonexus.admission.models import utcnow
from geonexus.geonode import GeoNode
from geonexus.operations import NodeGovernance, QuotaLedger, TenantLimits
from geonexus.operations.federation import FederationOperations
from geonexus.operations.workers import AuditWorker


def run(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    token_a, token_b = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    governance = NodeGovernance(
        QuotaLedger(output / "usage.sqlite3"),
        output / "workspaces",
        limits=lambda c: TenantLimits(daily_executions=1),
    )
    identities = {
        token_a: {
            "subject": "researcher-a",
            "tenant": "institution-a",
            "scopes": ["geo:execute", "geo:read-results"],
        },
        token_b: {
            "subject": "researcher-b",
            "tenant": "institution-b",
            "scopes": ["geo:execute", "geo:read-results"],
        },
    }
    node = GeoNode(
        name="operations-demo",
        enable_plugins=False,
        governance=governance,
        api_key_principals=identities,
    )

    def count(params, ctx):
        path = ctx.resolve_path("points.geojson")
        path.write_text(json.dumps({"type": "FeatureCollection", "features": params["features"]}))
        return {"count": len(params["features"]), "artifact": ctx.result_file("points.geojson")}

    node.register_skill("count.features", handler=count)
    server = node.start_in_thread(port=0).wait_until_ready()
    try:
        url = f"http://127.0.0.1:{server.port}"
        with httpx.Client(base_url=url, trust_env=False) as client:

            def execute(token, request):
                return client.post(
                    "/geomcp",
                    headers={"X-API-Key": token},
                    json={
                        "jsonrpc": "2.0",
                        "id": "demo",
                        "method": "geo.execute",
                        "params": {
                            "skill": "count.features",
                            "request_id": request,
                            "params": {
                                "features": [
                                    {
                                        "type": "Feature",
                                        "geometry": {"type": "Point", "coordinates": [120, 30]},
                                        "properties": {"synthetic": True},
                                    }
                                ]
                            },
                        },
                    },
                ).json()

            first = execute(token_a, "one")
            again = execute(token_a, "one")
            assert first["result"] == again["result"]
            quota = execute(token_a, "two")
            assert quota["error"]["code"] == 2010
            output_a = first["result"]["outputs"]
            href = output_a["artifact"]["href"]
            assert client.get(href, headers={"X-API-Key": token_a}).status_code == 200
            assert client.get(href, headers={"X-API-Key": token_b}).status_code == 403
            assert "result" in execute(token_b, "one")
            usage = client.get("/operations/quota", headers={"X-API-Key": token_a}).json()
        key_a, key_b, registry_key = [Ed25519PrivateKey.generate() for _ in range(3)]
        reviewers = {
            name: {
                "org": name + "-org",
                "public_key": key.public_key(),
                "checks": {"endpoint_reachable"},
            }
            for name, key in [("audit-a", key_a), ("audit-b", key_b)]
        }
        service = FederationOperations(
            output / "operations.sqlite3",
            registry_id="demo-registry",
            signing_key=registry_key,
            node_organizations={"demo-node": "provider-org"},
            reviewers=reviewers,
            daily_audits=10,
        )
        card = {
            "geocard_version": "1.0",
            "id": "demo.points",
            "name": "Synthetic points",
            "type": "data",
            "description": "Synthetic governance fixture; not a scientific product",
        }
        announcement = NodeAnnouncement(
            node=NodeDeclaration(
                node_id="demo-node", name="Demo", operator="Provider", endpoint=url
            ),
            revision=1,
            expires_at=utcnow() + timedelta(hours=1),
            resources=[ResourceDeclaration(card=card, version="1", visibility="public")],
        )
        service.track(announcement, "provider")
        owner = Principal(
            subject="provider", scopes={"nodes:heartbeat", "nodes:appeal", "nodes:withdraw"}
        )
        moderator = Principal(
            subject="local-moderator", scopes={"operations:moderate", "operations:audit"}
        )
        resolver = Principal(subject="independent-resolver", scopes={"operations:resolve"})
        now = service.clock()
        service.heartbeat(
            "demo-node",
            {
                "manifest_digest": announcement.digest,
                "sequence": 1,
                "issued_at": now,
                "expires_at": now + 60,
                "status": "available",
            },
            owner,
        )
        assert not service.state("demo-node")["self_report"]["independently_verified"]
        # This is a live 3-layer probe, signed by the enrolled independent demo inspector.
        worker = AuditWorker(
            service,
            reviewer="audit-a",
            private_key=key_a,
            endpoints={"demo-node": url},
            tools={"demo-node": ["count.features"]},
        )
        worker.tick()
        assert not worker.errors
        state = service.state("demo-node")
        assert state["receipts"][0]["outcome"] == "pass"
        retained = service.evidence(
            state["receipts"][0]["evidence_digest"],
            Principal(subject="viewer", scopes={"operations:read"}),
        )
        assert all(retained["layers"].values())
        case = service.open_case(
            "demo-node", "", "Synthetic discrepancy for recovery drill", moderator
        )
        service.appeal(case, "New live probe after investigation", owner)
        worker.next_at.clear()
        worker.tick()
        service.resolve_case(
            case,
            restore=True,
            note="Fresh independent probe verified; synthetic drill closed",
            actor=resolver,
        )
        service.withdraw("demo-node", "demo.points", "Synthetic owner withdrawal drill", owner)
        peer = FederationOperations(
            output / "peer.sqlite3",
            registry_id="peer-registry",
            signing_key=Ed25519PrivateKey.generate(),
            peer_keys={"demo-registry": registry_key.public_key()},
            home_registries={"demo-node": "demo-registry"},
        )
        peer.consume(
            "demo-registry",
            service.changes(),
            Principal(subject="peer-subscriber", scopes={"operations:sync"}),
        )
        with peer.db() as db:
            assert db.execute("select count(*) from op_tombstones").fetchone()[0] == 1
        report = {
            "fixture": "synthetic governance demonstration, not a scientific result",
            "transport": "real loopback HTTP",
            "isolation": "tenant B denied tenant A artifact; both can execute under separate quotas",
            "quota": {
                "second_unique_call": quota["error"]["code"],
                "idempotent_retry": True,
                "durable_usage": usage,
            },
            "evidence": {
                "self_report_is_proof": False,
                "probe_layers": retained["layers"],
                "receipt_signature": "Ed25519 verified",
            },
            "recovery": "owner appeal + fresh independent probe + separate resolver",
            "federation": "signed incremental withdrawal accepted only from pinned home registry",
            "state": service.state("demo-node"),
        }
        (output / "demo-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(
            json.dumps(
                {k: v for k, v in report.items() if k != "state"}, ensure_ascii=False, indent=2
            )
        )
        return report
    finally:
        server.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
