"""Actual node protocols, evidence, remediation and multi-node execution."""

import asyncio
import copy
import json
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from geonexus.admission import (
    AccessContext,
    AdmissionService,
    Evidence,
    NodeDeclaration,
    Principal,
    RatingPolicy,
)
from geonexus.admission.models import utcnow
from geonexus.admission.rating import rate_resource
from geonexus.geomcp import GeoMCPClient
from geonexus.node_factory import FactoryNode, Inventory, ResourceSpec
from geonexus.node_factory.execution import GovernedExecutor
from geonexus.node_factory.probes import probe_health, probe_resource
from geonexus.node_factory.project import generate_project, resource_from_metadata, scan_files
from geonexus.remediation import diagnose
from geonexus.remediation.journal import RepairJournal

PUBLISHER = Principal(
    subject="owner", scopes={"nodes:submit", "nodes:review", "observations:write"}
)
REVIEWER = Principal(subject="reviewer", scopes={"nodes:review"})
INSPECTOR = Principal(subject="inspector", scopes={"nodes:review", "observations:write"})
POLICY = RatingPolicy(
    version="readiness-v2", require_execution_verified=True, trusted_issuers={"inspector"}
)
ALLOWED = AccessContext(
    access_allowed=True,
    user_authorized=True,
    budget_available=True,
    sovereignty_allowed=True,
    contract_satisfied=True,
)
IN = {
    "type": "object",
    "required": ["rows"],
    "properties": {"rows": {"type": "array", "items": {"type": "object"}}},
    "additionalProperties": False,
}
OUT = {
    "type": "object",
    "required": ["total"],
    "properties": {"total": {"type": "number"}},
    "additionalProperties": False,
}


def inventory(tmp_path, node_id="peer", license="MIT", version="1.0.0"):
    (tmp_path / "population.csv").write_text("district,population\na,2\nb,3\n")
    common = dict(
        license=license,
        version=version,
        provider="Example provider",
        source="urn:example:synthetic",
        visibility="public",
    )
    return Inventory(
        node=NodeDeclaration(
            node_id=node_id, name=node_id, operator="Example owner", endpoint="http://testserver"
        ),
        resource_root=str(tmp_path),
        resources=[
            ResourceSpec(
                resource_id="data.population",
                kind="data",
                adapter="csv",
                name="Population",
                description="Synthetic fixture, not a real population estimate",
                path="population.csv",
                **common,
            ),
            ResourceSpec(
                resource_id="model.total",
                kind="model",
                adapter="python",
                name="Total",
                description="Synthetic summation method",
                handler="total",
                input_schema=IN,
                output_schema=OUT,
                **common,
            ),
            ResourceSpec(
                resource_id="compute.local",
                kind="compute",
                adapter="local-compute",
                name="CPU",
                description="Local machine inspection only",
                **common,
            ),
        ],
    )


def factory(tmp_path, **kwargs):
    return FactoryNode(
        inventory(tmp_path, **kwargs),
        api_key="fixture-key",
        handlers={"total": lambda p, c: {"total": sum(float(r["population"]) for r in p["rows"])}},
    )


def rpc(client, method, params, key=True):
    return client.post(
        "/geomcp",
        json={"jsonrpc": "2.0", "id": "test", "method": method, "params": params},
        headers={"X-API-Key": "fixture-key"} if key else {},
    )


def probe_and_review(service, built, client):
    a = built.announcement()
    service.submit(a, PUBLISHER)
    assert probe_health(service, a.node.node_id, INSPECTOR, client).outcome == "pass"
    for rid, params in [("data.population", {}), ("model.total", {"rows": [{"population": "1"}]})]:
        assert probe_resource(
            service, a.node.node_id, rid, INSPECTOR, client, params, authorized=True
        )["passed"]
    service.review(a.node.node_id, a.digest, REVIEWER, decision="approved", note="Test node")
    for r in a.resources:
        service.review(
            a.node.node_id,
            a.digest,
            REVIEWER,
            subject="resource",
            resource_id=r.resource_id,
            decision="approved",
            note="Test resource",
        )
    return a


def test_real_native_auth_data_and_model_contracts(tmp_path):
    built = factory(tmp_path)
    a = built.announcement()
    with TestClient(built.create_app()) as client:
        assert (
            rpc(client, "geo.execute", {"skill": a.resources[0].binding.tool}, False).status_code
            == 401
        )
        result = rpc(
            client,
            "geo.execute",
            {"skill": a.resources[0].binding.tool, "geocards": ["data.population"], "params": {}},
        ).json()["result"]
        assert result["outputs"]["data"]["rows"][1]["population"] == "3"
        result = rpc(
            client,
            "geo.invoke",
            {"model": "model.total", "inputs": {"rows": [{"population": "4"}]}},
        ).json()["result"]
        assert result["status"] == "succeeded" and result["outputs"]["total"] == 4
        bad = rpc(
            client, "geo.invoke", {"model": "model.total", "inputs": {"rows": "wrong"}}
        ).json()["result"]
        assert bad["status"] == "failed"
        assert built.node.server.capabilities()["model_invocation"]["compute_gate"] is False


def test_changed_file_requires_new_review(tmp_path):
    built = factory(tmp_path)
    old = built.announcement()
    (tmp_path / "population.csv").write_text("district,population\nc,999\n")
    with TestClient(built.create_app()) as client:
        result = rpc(
            client, "geo.execute", {"skill": old.resources[0].binding.tool, "params": {}}
        ).json()
        assert "error" in result
    # Rebuilding captures changed content, even with unchanged declared release label.
    newer = FactoryNode(
        built.inventory, api_key="fixture-key", handlers={"total": lambda p, c: {"total": 0}}
    ).announcement()
    assert old.digest != newer.digest


def test_factory_never_autoloads_installed_plugins(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "geonexus.geonode.node.discover_plugin_entry_points", lambda: pytest.fail("Plugin autoload")
    )
    factory(tmp_path)


@pytest.mark.parametrize("path", ["../outside.csv", "/etc/passwd"])
def test_file_escape_refused(tmp_path, path):
    inv = inventory(tmp_path)
    bad = inv.resources[0].model_copy(update={"path": path})
    with pytest.raises(ValueError):
        FactoryNode(inv.model_copy(update={"resources": [bad]}), api_key="k")


def test_symlink_escape_refused(tmp_path):
    inv = inventory(tmp_path)
    (tmp_path / "escape.csv").symlink_to("/etc/passwd")
    with pytest.raises(ValueError):
        FactoryNode(
            inv.model_copy(
                update={"resources": [inv.resources[0].model_copy(update={"path": "escape.csv"})]}
            ),
            api_key="k",
        )


def test_generation_missing_facts_stay_unknown_and_no_overwrite(tmp_path):
    inv = inventory(tmp_path, license=None, version=None)
    out = tmp_path / "generated"
    report = generate_project(inv, out)
    assert report["gaps"] >= 6
    assert len(scan_files(tmp_path)) == 1
    with pytest.raises(FileExistsError):
        generate_project(inv, out)
    built = factory(tmp_path, license=None, version=None)
    rating = rate_resource(built.announcement().resources[0], policy=POLICY)
    assert rating.grade == "not_ready" and any("release" in b for b in rating.blockers)


def test_existing_metadata_reuses_importer():
    metadata = {
        "name": "sum",
        "description": "Existing tool",
        "inputSchema": IN,
        "outputSchema": OUT,
        "license": "MIT",
    }
    spec = resource_from_metadata(
        "operator", metadata, adapter="python", handler="sum", version="1"
    )
    assert spec.kind == "skill" and spec.input_schema == IN and spec.handler == "sum"


def test_placeholder_license_and_snapshot_not_rewarded_v2(tmp_path):
    built = factory(tmp_path, license="Not stated; ask the team", version=None)
    r = built.announcement().resources[0]
    strict = rate_resource(r, policy=POLICY)
    legacy = rate_resource(r)
    assert strict.score < legacy.score and strict.grade == "not_ready"
    assert strict.observed_checks["scientific_validation"] == "unknown"


def test_private_node_metadata_and_artifact_routes_protected(tmp_path):
    inv = inventory(tmp_path)
    inv = inv.model_copy(
        update={
            "resources": [r.model_copy(update={"visibility": "restricted"}) for r in inv.resources]
        }
    )
    built = FactoryNode(inv, api_key="fixture-key", handlers={"total": lambda p, c: {"total": 0}})
    with TestClient(built.create_app()) as client:
        assert client.get("/capabilities").status_code == 401
        assert client.get("/capabilities", headers={"X-API-Key": "fixture-key"}).status_code == 200
        assert client.get("/health").status_code == 200
    assert built.node.server.artifact_roots == []
    with TestClient(built.create_app()) as client:
        assert (
            client.get(
                "/artifact", params={"path": __file__}, headers={"X-API-Key": "fixture-key"}
            ).status_code
            == 404
        )


def test_registered_python_only_no_config_eval(tmp_path):
    inv = inventory(tmp_path)
    with pytest.raises(ValueError):
        FactoryNode(inv, api_key="k")
    with pytest.raises(ValueError):
        FactoryNode(inv, api_key="")


def test_explicit_http_allowlist_and_credentials(tmp_path):
    common = dict(
        resource_id="http.model",
        kind="model",
        adapter="http-json",
        name="M",
        description="Existing HTTP model",
        input_schema=IN,
        output_schema=OUT,
    )
    with pytest.raises(ValueError):
        Inventory(
            node=inventory(tmp_path).node,
            resource_root=str(tmp_path),
            resources=[ResourceSpec(endpoint="https://example.org/invoke", **common)],
        )
    with pytest.raises(ValueError):
        ResourceSpec(endpoint="https://user:secret@example.org/invoke", **common)


def test_independent_probe_review_and_governed_plan(tmp_path):
    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "admission.sqlite3", POLICY)
    with TestClient(built.create_app()) as transport:
        with GeoMCPClient("http://testserver", api_key="fixture-key", client=transport) as client:
            a = probe_and_review(service, built, client)

        # Each dispatch gets a new authenticated client, as production credentials do.
        def clients(node):
            return GeoMCPClient(
                node.endpoint, api_key="fixture-key", client=TestClient(built.create_app())
            )

        executor = GovernedExecutor(
            service,
            reviewer=REVIEWER,
            context_provider=lambda n, r: ALLOWED,
            client_factory=clients,
        )
        steps = [
            {
                "id": "data",
                "node_id": a.node.node_id,
                "resource_id": "data.population",
                "manifest_digest": a.digest,
                "params": {},
            },
            {
                "id": "sum",
                "node_id": a.node.node_id,
                "resource_id": "model.total",
                "manifest_digest": a.digest,
                "params": {"rows": {"$step": "data", "path": ["data", "rows"]}},
            },
        ]
        result = executor.run(steps, synthetic=True)
        assert result["outputs"]["sum"]["total"] == 5
        assert len(result["result_manifest"]["provenance"]["steps"]) == 2
        service.review(
            a.node.node_id,
            a.digest,
            REVIEWER,
            subject="resource",
            resource_id="model.total",
            decision="revoked",
            note="Test revoke",
        )
        with pytest.raises(PermissionError):
            executor.run(steps, synthetic=True)


def test_assessment_governance_to_remediation_and_no_false_version_gap(tmp_path):
    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "service.sqlite3", POLICY)
    a = built.announcement()
    service.submit(a, PUBLISHER)
    document = service.assessment_document(a.node.node_id, REVIEWER)
    report = diagnose(document["snapshot"], document)
    assert not any(
        f["code"] in {"release_version_unknown", "formal_announcement_required"}
        for f in report["findings"]
    )
    bad = copy.deepcopy(document["snapshot"])
    bad["result"]["skills"][0]["input_schema"]["required"] = ["wrong"]
    with pytest.raises(ValueError):
        diagnose(bad, document)


def test_repair_closure_needs_new_facts_and_independent_fresh_proof(tmp_path):
    built = factory(tmp_path, license=None)
    service = AdmissionService(tmp_path / "service.sqlite3", POLICY)
    old = built.announcement()
    service.submit(old, PUBLISHER)
    journal = RepairJournal(tmp_path / "repairs.sqlite3", service)
    issue = next(
        i
        for i in journal.refresh(old.node.node_id, REVIEWER)
        if i["finding"]["code"] == "license_unknown"
        and i["finding"]["subject"] == "data.population"
    )
    with pytest.raises(ValueError):
        journal.close(old.node.node_id, issue["issue_id"], REVIEWER, note="Not fixed")
    inv = inventory(tmp_path).model_copy(update={"revision": 2})
    fixed = FactoryNode(inv, api_key="fixture-key", handlers={"total": lambda p, c: {"total": 0}})
    new = fixed.announcement()
    service.submit(new, PUBLISHER)
    with pytest.raises(ValueError):
        journal.close(new.node.node_id, issue["issue_id"], REVIEWER, note="Text alone is not proof")
    now = utcnow()
    r = new.resources[0]
    proof = Evidence(
        subject_digest=r.digest,
        check="license_verified",
        outcome="pass",
        issuer="inspector",
        observed_at=now,
        expires_at=now + timedelta(minutes=5),
        reference="urn:test:independent-license-review",
    )
    service.observe(new.node.node_id, proof, INSPECTOR)
    with pytest.raises(PermissionError):
        journal.close(new.node.node_id, issue["issue_id"], PUBLISHER, note="Self review")
    closed = journal.close(
        new.node.node_id, issue["issue_id"], REVIEWER, note="Independent proof reviewed"
    )
    assert next(i for i in closed if i["issue_id"] == issue["issue_id"])["status"] == "closed"
    assert any(e[1] == "closed" for e in journal.history(issue["issue_id"], REVIEWER))


def test_probe_refuses_self_attestation_and_missing_consent(tmp_path):
    built = factory(tmp_path)
    a = built.announcement()
    service = AdmissionService(tmp_path / "service.sqlite3", POLICY)
    service.submit(a, PUBLISHER)
    with pytest.raises(PermissionError):
        probe_resource(
            service, a.node.node_id, "data.population", INSPECTOR, None, {}, authorized=False
        )
    with pytest.raises(PermissionError):
        probe_resource(
            service, a.node.node_id, "data.population", PUBLISHER, None, {}, authorized=True
        )


def test_remote_schema_references_are_not_fetched(tmp_path):
    from geonexus.node_factory.factory import _validate

    with pytest.raises(ValueError):
        _validate({"$dynamicRef": "https://example.org/schema"}, {})


def test_official_mcp_adapter_reused(tmp_path):
    built = factory(tmp_path)
    server = built.mcp_server()
    tools = {t.name for t in asyncio.run(server.list_tools())}
    assert {"geo_describe", "geo_execute", "geo_invoke"} <= tools


def test_existing_callable_is_wrapped_without_eval(tmp_path):
    from geonexus.node_factory import callable_resource

    def scale(value: float, factor: float = 2) -> float:
        return value * factor

    spec, handlers = callable_resource(
        scale,
        "model.scale",
        kind="model",
        license="MIT",
        version="1",
        provider="Example",
        source="urn:test:scale",
        visibility="public",
    )
    assert spec.input_schema["required"] == ["value"]
    assert "default" not in json.dumps(spec.input_schema)
    inv = inventory(tmp_path).model_copy(update={"resources": [spec]})
    built = FactoryNode(inv, api_key="fixture-key", handlers=handlers)
    with TestClient(built.create_app()) as client:
        result = rpc(client, "geo.invoke", {"model": "model.scale", "inputs": {"value": 3}}).json()[
            "result"
        ]
        assert result["outputs"] == {"result": 6}

    def unsafe(value: '__import__("os").system("no")') -> str:
        return value

    with pytest.raises(ValueError):
        callable_resource(unsafe, "model.bad")


def test_snapshot_header_refuses_mismatched_target(tmp_path):
    built = factory(tmp_path)
    with TestClient(built.create_app()) as client:
        response = client.post(
            "/geomcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "geo.execute",
                "params": {"skill": "resource.data.population", "params": {}},
            },
            headers={"X-API-Key": "fixture-key", "X-GeoNexus-Manifest-Digest": "wrong"},
        )
        assert response.status_code == 409


def test_production_review_needs_fresh_node_and_execution_proof(tmp_path):
    built = factory(tmp_path)
    a = built.announcement()
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    service.submit(a, PUBLISHER)
    with pytest.raises(ValueError):
        service.review(
            a.node.node_id, a.digest, REVIEWER, decision="approved", note="No health yet"
        )
    with (
        TestClient(built.create_app()) as transport,
        GeoMCPClient("http://testserver", api_key="fixture-key", client=transport) as client,
    ):
        probe_health(service, a.node.node_id, INSPECTOR, client)
    service.review(a.node.node_id, a.digest, REVIEWER, decision="approved", note="Health checked")
    service.review(
        a.node.node_id,
        a.digest,
        REVIEWER,
        subject="resource",
        resource_id="data.population",
        decision="approved",
        note="Metadata checked",
    )
    decision = service.eligible(a.node.node_id, "data.population", a.digest, ALLOWED)
    assert not decision.allowed and any("execution" in s for s in decision.reasons)


def test_independent_proof_expiry_reopens_closed_issue(tmp_path):
    built = factory(tmp_path, license=None)
    old = built.announcement()
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    service.submit(old, PUBLISHER)
    journal = RepairJournal(tmp_path / "journal.sqlite3", service)
    issue = next(
        i
        for i in journal.refresh(old.node.node_id, REVIEWER)
        if i["finding"]["code"] == "license_unknown"
        and i["finding"]["subject"] == "data.population"
    )
    inv = inventory(tmp_path).model_copy(update={"revision": 2})
    new = FactoryNode(
        inv, api_key="fixture-key", handlers={"total": lambda p, c: {"total": 0}}
    ).announcement()
    service.submit(new, PUBLISHER)
    now = utcnow()
    evidence = Evidence(
        subject_digest=new.resources[0].digest,
        check="license_verified",
        outcome="pass",
        issuer="inspector",
        observed_at=now,
        expires_at=now + timedelta(seconds=1),
        reference="urn:test:license",
    )
    service.observe(new.node.node_id, evidence, INSPECTOR, now=now)
    journal.close(
        new.node.node_id,
        issue["issue_id"],
        REVIEWER,
        note="Independent reviewed fixture license",
        now=now,
    )
    rows = journal.refresh(new.node.node_id, REVIEWER, now=now + timedelta(seconds=2))
    assert next(r for r in rows if r["issue_id"] == issue["issue_id"])["status"] == "needs_retest"


def test_dependency_permission_and_revocation_gate(tmp_path):
    inv = inventory(tmp_path)
    resources = list(inv.resources)
    resources[1] = resources[1].model_copy(
        update={
            "metadata": {
                "composition": {"components": [{"id": "data.population", "required": True}]}
            }
        }
    )
    built = FactoryNode(
        inv.model_copy(update={"resources": resources}),
        api_key="fixture-key",
        handlers={"total": lambda p, c: {"total": 0}},
    )
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    with TestClient(built.create_app()) as transport:
        a = probe_and_review(
            service,
            built,
            GeoMCPClient("http://testserver", api_key="fixture-key", client=transport),
        )
    assert not service.eligible(a.node.node_id, "model.total", a.digest, ALLOWED).allowed
    assert service.eligible(
        a.node.node_id,
        "model.total",
        a.digest,
        ALLOWED,
        component_contexts={"data.population": ALLOWED},
    ).allowed
    service.review(
        a.node.node_id,
        a.digest,
        REVIEWER,
        subject="resource",
        resource_id="data.population",
        decision="revoked",
        note="Revoke dependency",
    )
    assert not service.eligible(
        a.node.node_id,
        "model.total",
        a.digest,
        ALLOWED,
        component_contexts={"data.population": ALLOWED},
    ).allowed


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"Location": "https://unapproved.example"}),
        httpx.Response(200, json={"unexpected": "not the declared output"}),
        httpx.Response(200, content=b"x" * 2000),
    ],
)
def test_http_redirect_contract_and_response_budget_enforced(tmp_path, monkeypatch, response):

    inv = inventory(tmp_path)
    calls = []
    spec = ResourceSpec(
        resource_id="model.http",
        kind="model",
        adapter="http-json",
        endpoint="https://approved.example/model",
        credential_ref="private-model",
        name="HTTP",
        description="Test HTTP",
        input_schema=IN,
        output_schema=OUT,
    )
    built = FactoryNode(
        inv.model_copy(
            update={
                "resources": [spec],
                "allowed_http_endpoints": [spec.endpoint],
                "max_file_bytes": 1000,
            }
        ),
        api_key="fixture-key",
        credentials=lambda ref: "private-fixture-key",
    )
    original = httpx.Client

    def transport(request):
        calls.append(str(request.url))
        return response

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(transport), **kwargs),
    )
    with pytest.raises(ValueError):
        built._calls["model.http"]({"rows": []}, None)
    assert calls == ["https://approved.example/model"]


def test_runtime_failure_turns_into_separate_remediation_findings(tmp_path):
    built = factory(tmp_path)
    a = built.announcement()
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    service.submit(a, PUBLISHER)
    (tmp_path / "population.csv").write_text("district,population\nc,9999\n")
    with TestClient(built.create_app()) as transport:
        probe = probe_resource(
            service,
            a.node.node_id,
            "data.population",
            INSPECTOR,
            GeoMCPClient("http://testserver", api_key="fixture-key", client=transport),
            {},
            authorized=True,
        )
    assert not probe["passed"]
    doc = service.assessment_document(a.node.node_id, REVIEWER)
    failures = [
        f for f in diagnose(doc["snapshot"], doc)["findings"] if f["code"] == "verification_failed"
    ]
    assert {f["check"] for f in failures} == {
        "execution_verified",
        "contract_verified",
        "data_access",
    }
    journal = RepairJournal(tmp_path / "journal.sqlite3", service)
    assert (
        len(
            [
                i
                for i in journal.refresh(a.node.node_id, REVIEWER)
                if i["finding"]["code"] == "verification_failed"
            ]
        )
        == 3
    )


def test_generation_reports_invalid_execution_schemas(tmp_path):
    inv = inventory(tmp_path)
    spec = inv.resources[1].model_copy(
        update={"input_schema": {"type": "object", "properties": {"field": {"type": "grid"}}}}
    )
    generate_project(inv.model_copy(update={"resources": [spec]}), tmp_path / "bad-project")
    issues = json.loads((tmp_path / "bad-project/readiness-gaps.json").read_text())
    assert any(i["code"] == "execution_schema_invalid" for i in issues)


def test_cli_generates_and_inspects_local_files(tmp_path):
    from geonexus.node_factory.__main__ import main

    inventory(tmp_path)
    assert (
        main(
            [
                "init",
                str(tmp_path),
                "--node-id",
                "generated",
                "--name",
                "Generated",
                "--operator",
                "Test operator",
                "--endpoint",
                "http://127.0.0.1:9876",
                "--include-local-compute",
                "--output",
                str(tmp_path / "project"),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "inspect",
                str(tmp_path / "project/inventory.json"),
                "--output",
                str(tmp_path / "inspected"),
            ]
        )
        == 0
    )
    assert (tmp_path / "inspected/remediation/agent-tasks.json").is_file()


def test_verifier_budget_and_consent_are_not_implicit(tmp_path):
    from geonexus.node_factory.verification import NodeVerifier

    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    runner = NodeVerifier(service, INSPECTOR, lambda node: None, max_probes=1)
    with pytest.raises(PermissionError):
        runner.run("node", {}, authorized=False)
    with pytest.raises(ValueError):
        runner.run("node", {"a": {}, "b": {}}, authorized=True)


def test_owner_proposal_is_snapshot_bound_and_does_not_deploy_or_approve(tmp_path):
    from geonexus.remediation import draft_binding

    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    announcement = built.announcement()
    service.submit(announcement, PUBLISHER)
    journal = RepairJournal(tmp_path / "repairs.sqlite3", service)
    issue = next(
        i
        for i in journal.refresh(announcement.node.node_id, REVIEWER)
        if i["finding"]["code"] == "model_contract_unverified"
    )
    document = service.assessment_document(announcement.node.node_id, REVIEWER)
    proposal = draft_binding(
        document["snapshot"], "resource.model.total", {"rows": [{"population": "2"}]}, {"total": 2}
    )
    stranger = Principal(subject="other-provider", scopes={"nodes:submit"})
    with pytest.raises(PermissionError):
        journal.propose(announcement.node.node_id, issue["issue_id"], stranger, proposal)
    result = journal.propose(announcement.node.node_id, issue["issue_id"], PUBLISHER, proposal)
    assert result["status"] == "proposed" and result["deployed"] is False
    assert service.admitted_catalog()["total"] == 0
    assert (
        service.declaration(announcement.node.node_id, REVIEWER)["manifest_digest"]
        == announcement.digest
    )
    revised = announcement.model_copy(update={"revision": 2})
    service.submit(revised, PUBLISHER)
    with pytest.raises(ValueError, match="different source snapshot"):
        journal.propose(announcement.node.node_id, issue["issue_id"], PUBLISHER, proposal)


def test_factory_disables_unreviewed_delegation_hints(tmp_path):
    built = factory(tmp_path)
    assert built.node.server.capabilities()["v2"] == {
        "contract_binding": False,
        "pushdown": False,
        "federation": False,
    }
    with TestClient(built.create_app()) as client:
        response = rpc(
            client,
            "geo.execute",
            {
                "skill": "resource.data.population",
                "geocards": ["data.population"],
                "params": {},
                "federated_sources": ["http://unreviewed.invalid"],
            },
        )
        assert "error" in response.json()


def test_task_acceptance_and_dispatch_budget_are_enforced(tmp_path):
    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    with (
        TestClient(built.create_app()) as transport,
        GeoMCPClient("http://testserver", api_key="fixture-key", client=transport) as client,
    ):
        announcement = probe_and_review(service, built, client)

    def clients(node):
        return GeoMCPClient(
            node.endpoint, api_key="fixture-key", client=TestClient(built.create_app())
        )

    executor = GovernedExecutor(
        service,
        reviewer=REVIEWER,
        context_provider=lambda n, r: ALLOWED,
        client_factory=clients,
        max_calls=1,
    )
    step = {
        "id": "data",
        "node_id": announcement.node.node_id,
        "manifest_digest": announcement.digest,
        "resource_id": "data.population",
    }
    with pytest.raises(ValueError, match="call budget"):
        executor.run([step, {**step, "id": "second"}], synthetic=True)
    with pytest.raises(ValueError, match="acceptance failed"):
        executor.run([step], synthetic=True, accept=lambda resource, output: False)


def test_generated_schema_files_match_published_contract_models():
    from pathlib import Path

    from geonexus.admission import Evidence
    from geonexus.admission.rating import Rating

    root = Path(__file__).parents[1] / "src/geonexus/data"
    for filename, model in [
        ("node-inventory.schema.json", Inventory),
        ("node-evidence.schema.json", Evidence),
        ("resource-rating.schema.json", Rating),
    ]:
        assert json.loads((root / filename).read_text()) == model.model_json_schema()


def test_adapter_and_python_code_changes_are_bound_to_snapshot(tmp_path):
    inv = inventory(tmp_path)

    def total(params, context):
        return {"total": 1}

    built = FactoryNode(inv, api_key="fixture-key", handlers={"total": total})
    original = built.announcement().digest
    assert built.announcement().digest == original

    def different(params, context):
        return {"total": 2}

    other = FactoryNode(inv, api_key="fixture-key", handlers={"total": different})
    assert other.announcement().digest != original
    total.__code__ = different.__code__
    with pytest.raises(ValueError, match="execution failed"):
        built._calls["model.total"]({"rows": []}, None)


def test_failed_node_capacity_verification_blocks_existing_admission(tmp_path):
    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    with (
        TestClient(built.create_app()) as transport,
        GeoMCPClient("http://testserver", api_key="fixture-key", client=transport) as client,
    ):
        announcement = probe_and_review(service, built, client)
    now = utcnow()
    service.observe(
        announcement.node.node_id,
        Evidence(
            subject_digest=announcement.digest,
            check="compute_verified",
            outcome="fail",
            issuer=INSPECTOR.subject,
            observed_at=now,
            expires_at=now + timedelta(minutes=1),
            reference="urn:test:failed-independent-capacity-test",
        ),
        INSPECTOR,
    )
    assert not service.eligible(
        announcement.node.node_id, "data.population", announcement.digest, ALLOWED
    ).allowed
    assert not any(r["state"]["executable"] for r in service.admitted_catalog()["items"])


def test_node_health_remediation_requires_independent_proof_and_reopens(tmp_path):
    built = factory(tmp_path)
    service = AdmissionService(tmp_path / "svc.sqlite3", POLICY)
    announcement = built.announcement()
    service.submit(announcement, PUBLISHER)
    journal = RepairJournal(tmp_path / "repairs.sqlite3", service)
    issue = next(
        i
        for i in journal.refresh(announcement.node.node_id, REVIEWER)
        if i["finding"]["code"] == "node_reachability_unverified"
    )
    with pytest.raises(ValueError, match="Finding still exists"):
        journal.close(announcement.node.node_id, issue["issue_id"], REVIEWER, note="No proof")
    now = utcnow()
    with (
        TestClient(built.create_app()) as transport,
        GeoMCPClient("http://testserver", api_key="fixture-key", client=transport) as client,
    ):
        probe_health(service, announcement.node.node_id, INSPECTOR, client, now=now, ttl_seconds=10)
    journal.close(
        announcement.node.node_id,
        issue["issue_id"],
        REVIEWER,
        note="Real independent health checked",
        now=now,
    )
    reopened = journal.refresh(announcement.node.node_id, REVIEWER, now=now + timedelta(seconds=11))
    assert (
        next(i for i in reopened if i["issue_id"] == issue["issue_id"])["status"] == "needs_retest"
    )
