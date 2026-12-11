import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from geonexus.admission import (
    AdmissionService,
    NodeAnnouncement,
    NodeDeclaration,
    Principal,
    ResourceDeclaration,
)
from geonexus.admission.models import utcnow
from geonexus.geomcp.models import ExecuteParams
from geonexus.geomcp.protocol import GeoMCPProtocolError
from geonexus.geonode import GeoNode
from geonexus.operations import (
    InvocationContext,
    NodeGovernance,
    QuotaLedger,
    TenantLimits,
    invocation,
)
from geonexus.operations.federation import FederationOperations, signed
from geonexus.operations.probes import ProbeManager
from geonexus.operations.transport import create_operations_app

ALL = {
    "nodes:submit",
    "nodes:review",
    "nodes:heartbeat",
    "nodes:appeal",
    "nodes:withdraw",
    "operations:read",
    "operations:audit",
    "operations:report",
    "operations:endorse",
    "operations:moderate",
    "operations:resolve",
    "operations:sync",
}


def actor(name):
    return Principal(subject=name, scopes=frozenset(ALL))


def announcement(revision=1):
    return NodeAnnouncement(
        node=NodeDeclaration(
            node_id="sample", name="Sample", operator="Owner", endpoint="http://127.0.0.1:8787"
        ),
        revision=revision,
        expires_at=utcnow() + timedelta(hours=1),
        resources=[
            ResourceDeclaration(
                card={
                    "geocard_version": "1.0",
                    "id": "sample.data",
                    "name": "Example",
                    "type": "data",
                    "description": "Example data",
                },
                version="1",
                visibility="public",
            )
        ],
    )


def ops(tmp_path, **kwargs):
    keys = {n: Ed25519PrivateKey.generate() for n in ["a", "b", "same"]}
    reviewers = {
        n: {
            "org": "owner-org" if n == "same" else n + "-org",
            "checks": {"endpoint_reachable", "execution_verified"},
            "public_key": key.public_key(),
        }
        for n, key in keys.items()
    }
    service = FederationOperations(
        tmp_path / "operations.sqlite3",
        registry_id="r1",
        signing_key=Ed25519PrivateKey.generate(),
        reviewers=reviewers,
        node_organizations={"sample": "owner-org"},
        **kwargs,
    )
    service.track(announcement(), "owner")
    return service, keys


def receipt(service, keys, reviewer="a", outcome="pass", card=""):
    challenge = service.challenge("sample", card=card, reviewer=reviewer, actor=actor("moderator"))
    body = {
        **challenge,
        "issued_at": service.clock(),
        "outcome": outcome,
        "evidence_digest": "a" * 64,
    }
    proof = signed(body, keys[reviewer])
    service.receipt(proof, actor(reviewer))
    return proof


def governed(tmp_path, handler=None, limits=None):
    ledger = QuotaLedger(tmp_path / "quota.sqlite3")
    gov = NodeGovernance(ledger, tmp_path / "workspaces", limits=lambda c: limits or TenantLimits())
    principals = {
        name: {
            "subject": name,
            "tenant": "tenant-" + name,
            "scopes": ["geo:execute", "geo:read-results"],
        }
        for name in ["alice", "bob"]
    }
    node = GeoNode(
        enable_plugins=False,
        workdir=tmp_path / "legacy",
        governance=gov,
        api_key_principals=principals,
    )

    def write(params, ctx):
        ctx.resolve_path("result.txt").write_text(ctx.tenant)
        return {"tenant": ctx.tenant, "subject": ctx.principal.subject, "workspace": ctx.workdir}

    node.register_skill("write", handler=handler or write)
    return node, gov


def execute(client, key="alice", request="one"):
    return client.post(
        "/geomcp",
        headers={"X-API-Key": key},
        json={
            "jsonrpc": "2.0",
            "id": "rpc",
            "method": "geo.execute",
            "params": {"skill": "write", "request_id": request, "params": {}},
        },
    )


def test_tenant_workspaces_results_and_idempotency(tmp_path):
    node, gov = governed(tmp_path)
    with TestClient(node.create_app()) as client:
        a = execute(client).json()["result"]
        b = execute(client, "bob").json()["result"]
        assert a["outputs"]["tenant"] == "tenant-alice"
        assert a["outputs"]["workspace"] != b["outputs"]["workspace"]
        assert execute(client).json()["result"] == a
        assert (
            client.get("/operations/results/one", headers={"X-API-Key": "alice"}).json()["result"]
            == a
        )
        assert (
            client.get("/operations/results/one", headers={"X-API-Key": "unknown"}).status_code
            == 403
        )
        assert (
            client.get(
                "/artifact",
                params={"path": a["outputs"]["workspace"] + "/result.txt"},
                headers={"X-API-Key": "bob"},
            ).status_code
            == 403
        )
    with gov.ledger.db() as db:
        assert (
            db.execute("SELECT count(*) FROM usage_events WHERE kind='settled'").fetchone()[0] == 2
        )


def test_result_acl_cannot_cross_subject_or_tenant(tmp_path):
    node, gov = governed(tmp_path)
    with TestClient(node.create_app()) as client:
        execute(client)
        assert (
            client.get("/operations/results/one", headers={"X-API-Key": "bob"}).status_code == 403
        )
    assert not (tmp_path / "legacy").exists()


def test_scope_and_body_cannot_impersonate(tmp_path):
    node, gov = governed(tmp_path)
    node.server.api_key_principals["reader"] = {
        "subject": "reader",
        "tenant": "tenant-alice",
        "scopes": ["geo:read-results"],
    }
    with TestClient(node.create_app()) as client:
        assert execute(client, "reader").status_code == 403
        response = client.post(
            "/geomcp",
            headers={"X-API-Key": "alice"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "geo.execute",
                "params": {
                    "skill": "write",
                    "tenant": "tenant-bob",
                    "principal": "bob",
                    "params": {},
                    "request_id": "fake",
                },
            },
        )
        assert response.json()["result"]["outputs"]["tenant"] == "tenant-alice"


def test_atomic_reserve_shared_concurrent_workers_and_restart(tmp_path):
    ledger = QuotaLedger(tmp_path / "quota.sqlite3")
    c = InvocationContext("alice", "org")
    limits = TenantLimits(max_concurrent=2)

    def reserve(i):
        try:
            ledger.reserve(c, str(i), str(i), limits)
            return True
        except GeoMCPProtocolError as e:
            assert e.code == 2010
            return False

    with ThreadPoolExecutor(max_workers=20) as pool:
        assert sum(pool.map(reserve, range(20))) == 2
    assert QuotaLedger(tmp_path / "quota.sqlite3").summary(c)["unreconciled"] == 2
    with ledger.db() as db:
        request = db.execute(
            "SELECT request FROM reservations ORDER BY request LIMIT 1"
        ).fetchone()[0]
    ledger.settle(c, request, cpu=2, result={"ok": True})
    ledger.settle(c, request, cpu=999, result={"wrong": True})
    assert ledger.result(c, request)["cpu"] == 2


def test_quota_budget_and_failed_output_are_settled(tmp_path):
    node, gov = governed(tmp_path, limits=TenantLimits(max_output_bytes=1, daily_executions=1))
    with TestClient(node.create_app()) as client:
        first = execute(client).json()
        assert first["error"]["code"] == 2010
        assert execute(client, request="two").json()["error"]["code"] == 2010
    assert gov.ledger.summary(InvocationContext("alice", "tenant-alice"))["unreconciled"] == 0


def test_safe_workspace_and_tenant_credential_resolver(tmp_path):
    from geonexus.geonode.skill import SkillContext

    ctx = SkillContext(workdir=str(tmp_path), principal=InvocationContext("a", "t"))
    with pytest.raises(PermissionError):
        ctx.resolve_path("../escape")
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    (tmp_path / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(PermissionError):
        ctx.resolve_path("link/file")
    seen = []
    ctx.credential_resolver = lambda principal, resource, reference: (
        seen.append((principal.tenant, resource, reference)) or "private"
    )
    assert ctx.credential("card", "secret-ref") == "private"
    assert seen == [("t", "card", "secret-ref")]


def test_background_probe_never_blocks_registry_reads(tmp_path):
    from geonexus.registry.server import RegistryServer

    registry = RegistryServer(health_probe=True)
    event = threading.Event()
    registry.probes.close()
    registry.probes = ProbeManager(
        workers=2, probe=lambda url: event.wait(1) or {"transport": True}, audit_budget=2
    )
    for i in range(30):
        card = {
            "geocard_version": "1.0",
            "id": str(i),
            "name": "card",
            "type": "data",
            "description": "Card",
        }
        registry.register(card, f"http://node{i}.example")
    start = time.monotonic()
    snapshot = registry.nodes()
    assert time.monotonic() - start < 0.2
    assert len(registry.probes.pending) <= 2
    assert all(v["observation"]["status"] == "unverified" for v in snapshot["nodes"].values())
    event.set()
    registry.close()


def test_self_reports_are_short_leases_not_proof_and_cannot_replay(tmp_path):
    service, _ = ops(tmp_path)
    now = time.time()
    body = {
        "manifest_digest": announcement().digest,
        "sequence": 1,
        "issued_at": now,
        "expires_at": now + 100,
        "status": "available",
    }
    assert not service.heartbeat("sample", body, actor("owner"))["independently_verified"]
    assert service.state("sample")["review_status"] == "unverified"
    with pytest.raises(ValueError):
        service.heartbeat("sample", body, actor("owner"))
    with pytest.raises(PermissionError):
        service.heartbeat("sample", {**body, "sequence": 2}, actor("someone"))


def test_independent_scoped_review_signature_replay_and_conflict(tmp_path):
    service, keys = ops(tmp_path)
    with pytest.raises(PermissionError):
        service.challenge("sample", reviewer="same", actor=actor("mod"))
    proof = receipt(service, keys)
    with pytest.raises(ValueError):
        service.receipt(proof, actor("a"))
    receipt(service, keys, "b", "fail")
    assert service.state("sample")["review_status"] == "conflicting"
    assert "review_conflict" in service.blockers("sample")
    service.adjudicate(
        proof["payload"]["challenge"],
        "External evidence disproved this observation",
        actor("adjudicator"),
    )
    assert service.state("sample")["review_status"] == "observed"
    assert "independent_check_failed" in service.blockers("sample")


def test_forged_receipt_and_changed_digest_rejected(tmp_path):
    service, keys = ops(tmp_path)
    challenge = service.challenge("sample", reviewer="a", actor=actor("mod"))
    proof = signed({**challenge, "outcome": "pass", "evidence_digest": "a" * 64}, keys["b"])
    with pytest.raises(PermissionError):
        service.receipt(proof, actor("a"))
    service.track(announcement(2), "owner")
    with pytest.raises(ValueError):
        service.receipt(
            signed({**challenge, "outcome": "pass", "evidence_digest": "a" * 64}, keys["a"]),
            actor("a"),
        )


def test_quarantine_appeal_restore_requires_independence_and_evidence(tmp_path):
    service, keys = ops(tmp_path)
    case = service.open_case(
        "sample", "sample.data", "Observed false declaration; see evidence", actor("moderator")
    )
    service.appeal(case, "Corrected and request retest", actor("owner"))
    with pytest.raises(PermissionError):
        service.resolve_case(case, restore=True, note="self", actor=actor("owner"))
    with pytest.raises(ValueError):
        service.resolve_case(case, restore=True, note="no proof", actor=actor("adjudicator"))
    receipt(service, keys, card="sample.data")
    service.resolve_case(
        case, restore=True, note="Retest evidence reviewed", actor=actor("adjudicator")
    )
    assert "local_quarantine" not in service.blockers("sample", "sample.data")


def test_revisions_discard_old_observations_and_budget_is_bounded(tmp_path):
    service, keys = ops(tmp_path, daily_audits=1)
    receipt(service, keys)
    assert service.state("sample")["receipts"]
    service.track(announcement(2), "owner")
    assert not service.state("sample")["receipts"]
    with pytest.raises(ValueError):
        service.challenge("sample", actor=actor("mod"))


def test_signed_incremental_withdrawal_scope_cursor_and_reinstatement(tmp_path):
    source, keys = ops(tmp_path)
    target = FederationOperations(
        tmp_path / "target.sqlite3",
        registry_id="r2",
        signing_key=Ed25519PrivateKey.generate(),
        peer_keys={"r1": source.signing_key.public_key()},
        home_registries={"sample": "r1"},
    )
    source.withdraw("sample", "sample.data", "Owner withdrawal", actor("owner"))
    batch = source.changes()
    assert target.consume("r1", batch, actor("sync"))["cursor"] == 1
    assert target.consume("r1", batch, actor("sync"))["cursor"] == 1
    assert target.changes()["items"] == []  # no echo/automatic re-export
    source.track(announcement(2), "owner")
    receipt(source, keys, card="sample.data")
    source.reinstate(
        "sample", "sample.data", "Higher revision independently checked", actor("adjudicator")
    )
    assert target.consume("r1", source.changes(after=1), actor("sync"))["cursor"] == 2
    with target.db() as db:
        assert db.execute("SELECT count(*) FROM op_tombstones").fetchone()[0] == 0
    altered = json.loads(json.dumps(batch))
    altered["items"][0]["payload"]["node"] = "other"
    with pytest.raises(PermissionError):
        target.consume("r1", altered, actor("sync"))


def test_operations_http_requires_real_identity_and_bounded_body(tmp_path):
    service, keys = ops(tmp_path)
    app = create_operations_app(
        service,
        lambda request: actor("admin") if request.headers.get("X-API-Key") == "test" else None,
    )
    with TestClient(app) as client:
        assert client.get("/operations/nodes").status_code == 401
        assert (
            client.get("/operations/nodes", headers={"X-API-Key": "test"}).json()["items"][0][
                "node"
            ]
            == "sample"
        )
        assert (
            client.post(
                "/operations/nodes/sample/challenge", headers={"X-API-Key": "test"}, json={}
            ).status_code
            == 200
        )
        assert (
            client.post("/operations/receipts", content=b"x" * (512 * 1024 + 1)).status_code == 413
        )


def test_sync_and_async_share_node_quota_and_authenticated_worker(tmp_path):
    from geonexus.geotask.backend import ExecutionContext
    from geonexus.geotask.model import GeoTask
    from geonexus.operations.tasks import NodeTaskBackend

    node, gov = governed(tmp_path, limits=TenantLimits(daily_executions=1))
    identity = InvocationContext("alice", "tenant-alice")
    backend = NodeTaskBackend(
        node.server, revalidate=lambda context: context.subject == "alice", max_workers=1
    )
    try:
        task = GeoTask(task_id="async-one", kind="skill", spec={"skill": "write"})
        backend.authorize(task, identity)
        assert task.tenant == identity.namespace
        handle = backend.submit(task, ExecutionContext(task))
        assert handle.token.result(timeout=5).outputs["outputs"]["subject"] == "alice"
        with invocation(identity), pytest.raises(GeoMCPProtocolError) as error:
            node.server.execute(ExecuteParams(skill="write", request_id="sync-two"))
        assert error.value.code == 2010
        # Mutable task owner/tenant fields cannot manufacture execution identity.
        forged = GeoTask(
            task_id="forged",
            kind="skill",
            tenant=identity.namespace,
            owner="alice",
            spec={"skill": "write"},
        )
        assert backend.submit(forged, ExecutionContext(forged)).token.result(timeout=5).error
    finally:
        backend._pool.shutdown(wait=True)


def test_tenant_first_scheduler_fairness_cannot_be_gamed_by_many_owners():
    from geonexus.geotask.model import GeoTask
    from geonexus.geotask.scheduler import Scheduler

    scheduler = Scheduler()
    tasks = [
        GeoTask(task_id=f"a{i}", kind="skill", tenant="a", owner=f"a-{i}", spec={"skill": "write"})
        for i in range(10)
    ]
    tasks += [GeoTask(task_id="b", kind="skill", tenant="b", owner="b", spec={"skill": "write"})]
    assert {t.tenant for t in scheduler._fair_order(tasks)[:2]} == {"a", "b"}


def test_admission_rating_and_remediation_use_endorsed_current_peer_evidence(tmp_path):
    from geonexus.admission.rating import RatingPolicy
    from geonexus.remediation.journal import RepairJournal

    admission = AdmissionService(
        tmp_path / "admission.sqlite3", RatingPolicy(trusted_issuers=frozenset({"a", "b"}))
    )
    service, keys = ops(tmp_path, admission=admission)
    admission.operations = service
    admission.submit(announcement(), actor("owner"))
    proof = receipt(service, keys)
    service.publish_evidence("sample", proof["payload"]["challenge"], actor("endorser"))
    assert (
        admission.evidence_status("sample", announcement().digest, actor("reviewer"))[
            "endpoint_reachable"
        ]
        == "pass"
    )
    service.open_case("sample", "", "Owner capacity report needs remediation", actor("moderator"))
    journal = RepairJournal(tmp_path / "repairs.sqlite3", admission)
    issues = journal.refresh("sample", actor("reviewer"))
    assert any(i["finding"]["code"] == "operations_reconciliation_required" for i in issues)
    service.adjudicate(
        proof["payload"]["challenge"],
        "Independent evidence contradicted the signed report",
        actor("adjudicator"),
    )
    assert (
        admission.evidence_status("sample", announcement().digest, actor("reviewer")).get(
            "endpoint_reachable"
        )
        != "pass"
    )


def test_platform_signature_assertion_binds_body_and_rejects_replay(tmp_path):
    import hashlib
    import hmac

    from geonexus.operations.transport import GatewayIdentity

    service, keys = ops(tmp_path)
    key = "only-local-testing-key-with-32-characters"
    app = create_operations_app(service, GatewayIdentity(service, key, ALL))
    path = "/operations/nodes"
    stamp = str(int(time.time()))
    nonce = "b" * 32
    principal = "ruoyi:1"
    data = "\n".join([stamp, nonce, "GET", path, principal, hashlib.sha256(b"").hexdigest()])
    headers = {
        "X-Geo-Ops-Actor": principal,
        "X-Geo-Ops-Time": stamp,
        "X-Geo-Ops-Nonce": nonce,
        "X-Geo-Ops-Signature": hmac.new(key.encode(), data.encode(), hashlib.sha256).hexdigest(),
    }
    with TestClient(app) as client:
        assert client.get(path, headers=headers).status_code == 200
        assert client.get(path, headers=headers).status_code == 403
        assert client.get(path + "/sample", headers=headers).status_code == 403


def test_official_mcp_identity_is_per_call_even_when_session_is_reused(tmp_path):
    import httpx
    import uvicorn

    from geonexus.mcp_adapter import create_streamable_http_app

    node, gov = governed(tmp_path)
    server = uvicorn.Server(
        uvicorn.Config(
            create_streamable_http_app(node.server), host="127.0.0.1", port=0, log_level="error"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert server.started
        port = server.servers[0].sockets[0].getsockname()[1]

        def decode(response):
            if response.headers.get("content-type", "").startswith("application/json"):
                return response.json()
            return json.loads(
                next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
            )

        headers = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        }
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            init = client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"},
                    },
                },
            )
            assert init.status_code == 200
            headers["MCP-Session-Id"] = init.headers["mcp-session-id"]
            client.post(
                "/mcp",
                headers=headers,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
            for i, key in enumerate(["alice", "bob"], 2):
                response = client.post(
                    "/mcp",
                    headers={**headers, "X-API-Key": key},
                    json={
                        "jsonrpc": "2.0",
                        "id": i,
                        "method": "tools/call",
                        "params": {
                            "name": "geo_execute",
                            "arguments": {"skill": "write", "request_id": "mcp-one"},
                        },
                    },
                )
                result = decode(response)["result"]
                assert not result.get("isError"), result
                output = json.loads(result["content"][0]["text"])
                assert output["outputs"]["subject"] == key
        with gov.ledger.db() as db:
            assert (
                db.execute("SELECT count(*) FROM reservations WHERE request='mcp-one'").fetchone()[
                    0
                ]
                == 2
            )
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_subscription_pulls_only_enrolled_origin_and_cursor_survives_restart(tmp_path):
    import httpx

    from geonexus.operations.workers import RegistrySubscriptions

    source, keys = ops(tmp_path)
    source.withdraw("sample", "sample.data", "Withdraw old product", actor("owner"))
    target = FederationOperations(
        tmp_path / "target.sqlite3",
        registry_id="r2",
        signing_key=Ed25519PrivateKey.generate(),
        peer_keys={"r1": source.signing_key.public_key()},
        home_registries={"sample": "r1"},
    )
    calls = []

    def respond(request):
        calls.append(request)
        assert request.url.host == "r1.test"
        return httpx.Response(200, json=source.changes(after=int(request.url.params["after"])))

    worker = RegistrySubscriptions(
        target,
        {"r1": {"url": "http://r1.test", "api_key": "only-sync-scope"}},
        transport=httpx.MockTransport(respond),
    )
    assert worker.pull("r1")["cursor"] == 1
    assert worker.pull("r1")["cursor"] == 1
    assert calls[1].url.params["after"] == "1"
    assert calls[0].headers["X-API-Key"] == "only-sync-scope"
    with pytest.raises(KeyError):
        worker.pull("unconfigured")


def test_probe_layers_detect_empty_promised_binding_but_accept_catalog_only_node():
    from unittest.mock import patch

    import httpx

    from geonexus.operations.probes import protocol_probe

    def response(request):
        if request.method == "GET":
            return httpx.Response(200, json={"status": "ok"})
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {"status": "ok"}
                if body["method"] == "geo.health"
                else {"skills": [], "tools": []},
            },
        )

    real = httpx.Client
    with patch(
        "httpx.Client", lambda **kwargs: real(transport=httpx.MockTransport(response), **kwargs)
    ):
        assert all(protocol_probe("http://node.test").values())
        assert not protocol_probe("http://node.test", expected_tools=["advertised-tool"])[
            "bindings"
        ]


def test_meter_failure_preserves_reservation_and_never_reruns(tmp_path):
    node, gov = governed(tmp_path)

    class Meter:
        calls = 0

        def start(self, context, request):
            return request

        def finish(self, token):
            self.calls += 1
            raise RuntimeError("subprocess counter unavailable")

    meter = Meter()
    gov.usage_meter = meter
    with TestClient(node.create_app()) as client:
        response = execute(client, request="meter-uncertain")
        assert response.json()["error"]["code"] == 2013
        assert execute(client, request="meter-uncertain").json()["error"]["code"] == 2013
        assert meter.calls == 1
    with gov.ledger.db() as db:
        assert db.execute("select status from reservations").fetchone()[0] == "running"
        assert (
            db.execute(
                "select count(*) from usage_events where kind='reconciliation_required'"
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize(
    "payload", [None, [], {"reviewer": []}, {"reviewer": "a", "issued_at": "now"}]
)
def test_malformed_signed_receipts_fail_closed_without_storage(tmp_path, payload):
    service, keys = ops(tmp_path)
    with pytest.raises(ValueError):
        service.receipt({"payload": payload, "signature": "x"}, actor("a"))
    assert service.state("sample")["receipts"] == []


def test_invalid_heartbeat_numeric_types_and_review_notes_are_rejected(tmp_path):
    service, keys = ops(tmp_path)
    now = service.clock()
    body = dict(
        manifest_digest=announcement().digest,
        sequence=1,
        issued_at="now",
        expires_at=now + 60,
        status="available",
    )
    with pytest.raises(ValueError):
        service.heartbeat("sample", body, actor("owner"))
    with pytest.raises(ValueError):
        service.open_case("sample", "", None, actor("moderator"))
    with pytest.raises(ValueError):
        service.consume("r2", {"origin": "r2", "items": None, "cursor": 0}, actor("sync"))


def test_authenticated_result_files_and_total_artifact_budget(tmp_path):
    def produce(params, ctx):
        ctx.resolve_path("answer.geojson").write_text('{"type":"FeatureCollection","features":[]}')
        return {"file": ctx.result_file("answer.geojson")}

    node, gov = governed(tmp_path, handler=produce)
    with TestClient(node.create_app()) as client:
        output = execute(client).json()["result"]

        # Runtime wraps handler outputs; locate the scoped URL without guessing workdir.
        def find(value):
            if isinstance(value, dict):
                if "href" in value:
                    return value["href"]
                for item in value.values():
                    result = find(item)
                    if result:
                        return result

        href = find(output)
        assert href and client.get(href, headers={"X-API-Key": "alice"}).status_code == 200
        assert client.get(href, headers={"X-API-Key": "bob"}).status_code == 403
        assert client.get(href).status_code == 403
        # A symlink created after the run cannot turn an owned result into an export escape.
        workspace = next((gov.root / next(gov.root.iterdir()).name).iterdir())
        (workspace / "escape").symlink_to(tmp_path)
        assert (
            client.get(
                href.rsplit("/", 1)[0] + "/escape/private", headers={"X-API-Key": "alice"}
            ).status_code
            == 403
        )

    def large(params, ctx):
        ctx.resolve_path("large.bin").write_bytes(b"x" * 1024)
        return {}

    other, _ = governed(
        tmp_path / "other", handler=large, limits=TenantLimits(max_output_bytes=128)
    )
    with TestClient(other.create_app()) as client:
        assert execute(client).json()["error"]["code"] == 2010


def test_policy_credentials_include_issuer_and_owner_reconciliation_is_audited(
    tmp_path, monkeypatch
):
    from geonexus.operations.config import node_policy

    monkeypatch.setenv("NODE_KEY", "test-only")
    monkeypatch.setenv("RESOURCE_KEY", "secret-test-only")
    path = tmp_path / "policy.json"
    path.write_text(
        json.dumps(
            {
                "state_dir": "private",
                "principals": [
                    {
                        "key_env": "NODE_KEY",
                        "subject": "a",
                        "tenant": "one",
                        "scopes": ["geo:execute"],
                    }
                ],
                "credentials": [
                    {
                        "issuer": "org-a",
                        "tenant": "one",
                        "resource": "card",
                        "reference": "credential-ref",
                        "key_env": "RESOURCE_KEY",
                    }
                ],
            }
        )
    )
    governance, _ = node_policy(path)
    a = InvocationContext(subject="a", tenant="one", issuer="org-a")
    assert governance.credentials(a, "card", "credential-ref") == "secret-test-only"
    with pytest.raises(PermissionError):
        governance.credentials(
            InvocationContext(subject="a", tenant="one", issuer="org-b"), "card", "credential-ref"
        )
    governance.ledger.reserve(a, "unknown", "hash", TenantLimits())
    proof = {
        "operator": "local-owner",
        "reason": "verified worker counters",
        "evidence_digest": "a" * 64,
    }
    governance.ledger.settle(a, "unknown", cpu=3, error="reconciled", reconciliation=proof)
    governance.ledger.settle(a, "unknown", cpu=30, error="reconciled", reconciliation=proof)
    assert governance.ledger.result(a, "unknown")["cpu"] == 3
    with governance.ledger.db() as db:
        events = list(db.execute("select payload from usage_events where kind='settled'"))
        assert len(events) == 1 and json.loads(events[0][0])["reconciliation"] == proof


def test_retained_layer_evidence_is_exact_and_never_an_arbitrary_secret_blob(tmp_path):
    service, _ = ops(tmp_path)
    layers = {"transport": True, "protocol": True, "bindings": False}
    digest = service.record_probe_evidence(layers)
    assert service.evidence(digest, actor("viewer"))["layers"] == layers
    with pytest.raises(ValueError):
        service.record_probe_evidence({**layers, "token": "must-not-retain"})


def test_legacy_oge_adapter_refuses_shared_credentials_for_governed_context(tmp_path, monkeypatch):
    from geonexus.adapters.oge_credential import OgeCredential
    from geonexus.adapters.oge_skill import OgeSkillAdapter
    from geonexus.geonode.skill import SkillContext

    context = SkillContext(
        principal=InvocationContext(subject="a", tenant="institution-a"), tenant="institution-a"
    )
    adapter = OgeSkillAdapter(credential=OgeCredential(username="global-must-not-be-used"))
    with pytest.raises(PermissionError, match="ServiceBinding"):
        adapter._execute_operator("operator", {}, context)
    resolved = []
    context.credential_resolver = lambda identity, resource, ref: (
        resolved.append((identity.tenant, resource, ref)) or OgeCredential(username=identity.tenant)
    )
    adapter.credential_bindings = {"operator": ("card", "oge-secret-ref")}

    class Result:
        status = "completed"
        process_id = "demo"
        cog_url = None

    class Executor:
        def __init__(self, *, credential, audit_callback):
            assert credential.username == "institution-a"

        def execute(self, *args, **kwargs):
            return Result()

    monkeypatch.setattr("geonexus.adapters.oge_skill.OgeExecutor", Executor)
    adapter._execute_operator("operator", {}, context)
    assert resolved == [("institution-a", "card", "oge-secret-ref")]


def test_owner_lease_reporter_sequence_survives_restart_and_proof_is_not_forged(tmp_path):
    import httpx

    from geonexus.operations.workers import LeaseReporter

    service, _ = ops(tmp_path)
    sequences = []

    def receive(request):
        assert request.headers["X-API-Key"] == "owner-test-key"
        body = json.loads(request.content)
        sequences.append(body["sequence"])
        return httpx.Response(200, json=service.heartbeat("sample", body, actor("owner")))

    ledger = QuotaLedger(tmp_path / "local-owner.sqlite3")
    options = dict(
        registry_url="http://registry.test",
        node_id="sample",
        api_key="owner-test-key",
        manifest_digest=lambda: announcement().digest,
        status=lambda: "available",
        transport=httpx.MockTransport(receive),
    )
    LeaseReporter(ledger, **options).tick()
    LeaseReporter(ledger, **options).tick()
    assert sequences == [1, 2]
    assert service.state("sample")["self_report"]["independently_verified"] is False


def test_invalid_http_rpc_shapes_keep_protocol_errors_not_server_exceptions(tmp_path):
    node, _ = governed(tmp_path)
    with TestClient(node.create_app()) as client:
        for value in [None, [], 123, "invalid"]:
            response = client.post(
                "/geomcp", content=json.dumps(value), headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 400 and response.json()["error"]["code"] == -32600


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _settle(manager: ProbeManager, url: str, clock: _Clock) -> dict:
    manager.refresh([url])
    deadline = time.monotonic() + 5
    while manager.pending and time.monotonic() < deadline:
        time.sleep(0.01)
    return manager.snapshot(url)


def test_healthy_nodes_are_reprobed_before_their_observation_expires():
    clock, up = _Clock(), {"ok": True}

    def probe(url):
        if not up["ok"]:
            raise ConnectionError("refused")
        return {"transport": True}

    manager = ProbeManager(ttl=10, probe=probe, clock=clock)
    assert _settle(manager, "http://n", clock)["status"] == "available"
    clock.now += 7.6  # past refresh-ahead (7.5s), still inside the 10s TTL
    up["ok"] = False
    assert manager.snapshot("http://n")["status"] == "available"  # not lapsed to unknown
    assert _settle(manager, "http://n", clock)["status"] == "unavailable"
    manager.close()


def test_failed_observation_stays_valid_until_backed_off_reprobe():
    clock = _Clock()

    def probe(url):
        raise ConnectionError("refused")

    manager = ProbeManager(ttl=1, probe=probe, clock=clock)
    assert _settle(manager, "http://down", clock)["status"] == "unavailable"
    clock.now += 5  # well past the 1s TTL, but before the ≥12s backoff
    assert manager.snapshot("http://down")["status"] == "unavailable"
    manager.close()


def test_refresh_ahead_must_precede_expiry():
    with pytest.raises(ValueError):
        ProbeManager(refresh_ahead=1.0)
