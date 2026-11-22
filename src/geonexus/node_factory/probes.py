"""Explicit authorized execution probes; never run from metadata discovery."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, cast

from ..admission import Evidence, Principal
from ..admission.models import digest, utcnow
from ..geocard import GeoCard
from .factory import _validate


def probe_resource(
    service,
    node_id: str,
    resource_id: str,
    inspector: Principal,
    client,
    params: dict,
    *,
    authorized: bool,
    now=None,
    ttl_seconds=300,
):
    """Host supplies authenticated inspector, scoped client and explicit probe consent.

    Reads the exact declared tool, checks the live descriptor and actual output,
    and records fresh independent execution evidence. No source/science claim.
    """
    if authorized is not True:
        raise PermissionError("Execution probes require explicit authorization")
    if inspector.subject not in service.policy.trusted_issuers:
        raise PermissionError("Inspector is not trusted")
    inspector.require("observations:write")
    inspector.require("nodes:review")
    snapshot = service.declaration(node_id, inspector)
    if snapshot["submitted_by"] == inspector.subject:
        raise PermissionError("Publisher cannot independently probe its own node")
    from ..admission import NodeAnnouncement

    announcement = NodeAnnouncement.model_validate(snapshot["announcement"])
    if client.base_url.rstrip("/") != announcement.node.endpoint:
        raise ValueError("Probe client is not bound to the declared node")
    resource = next(r for r in announcement.resources if r.resource_id == resource_id)
    if not resource.binding:
        raise ValueError("Resource has no executable binding")
    if not 1 <= ttl_seconds <= 3600:
        raise ValueError("Probe TTL out of bounds")
    now = now or utcnow()
    if now >= announcement.expires_at:
        raise ValueError("Cannot probe expired declaration")
    _validate(resource.binding.input_schema, params)
    client.expected_manifest_digest = announcement.digest
    failure = False
    output = None
    try:
        description = client.describe(geocards=[resource_id])
        actual = next(c for c in description["geocards"] if c["id"] == resource_id)
        if GeoCard.from_dict(actual).to_dict() != GeoCard.from_dict(resource.card).to_dict():
            raise ValueError("Live GeoCard differs from reviewed declaration")
        tool = next(s for s in description["skills"] if s["name"] == resource.binding.tool)
        if (
            tool.get("input_schema") != resource.binding.input_schema
            or tool.get("output_schema") != resource.binding.output_schema
        ):
            raise ValueError("Live execution schema differs from declaration")
        result = client.execute(resource.binding.tool, geocards=[resource_id], params=params)
        if result.get("status") != "ok":
            raise ValueError("Execution did not succeed")
        output = result["outputs"]
        _validate(resource.binding.output_schema, output)
        if resource.card["type"] == "data":
            expected = (resource.card.get("x-geonexus") or {}).get("content_digest")
            if not expected or digest(output.get("data")) != expected:
                raise ValueError("Actual data content does not match declared snapshot")
    except Exception:
        failure = True
    # Store only hashes, never raw credentials, samples, endpoint error bodies or payloads.
    reference = "urn:probe:" + digest({"input": params, "output": output, "failed": failure})
    checks = ["execution_verified", "contract_verified"]
    if resource.card["type"] == "data":
        checks.append("data_access")
    entries = []
    for check in checks:
        entry = Evidence(
            subject_digest=resource.digest,
            check=cast(Any, check),
            outcome="fail" if failure else "pass",
            issuer=inspector.subject,
            observed_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
            reference=reference,
        )
        service.observe(node_id, entry, inspector, now=now)
        entries.append(entry.model_dump(mode="json"))
    return {
        "passed": not failure,
        "observations": entries,
        "scientific_validation": "unknown",
        "output_digest": digest(output) if output is not None else None,
    }


def probe_health(service, node_id, inspector, client, *, now=None, ttl_seconds=60):
    from ..admission import NodeAnnouncement

    inspector.require("nodes:review")
    inspector.require("observations:write")
    snapshot = service.declaration(node_id, inspector)
    if (
        snapshot["submitted_by"] == inspector.subject
        or inspector.subject not in service.policy.trusted_issuers
    ):
        raise PermissionError("Independent trusted inspector required")
    announcement = NodeAnnouncement.model_validate(snapshot["announcement"])
    if client.base_url.rstrip("/") != announcement.node.endpoint or not 1 <= ttl_seconds <= 3600:
        raise ValueError("Probe target or TTL invalid")
    now = now or utcnow()
    if now >= announcement.expires_at:
        raise ValueError("Declaration expired")
    try:
        response = client.health()
        passed = response.get("status") == "ok" and response.get("node") == announcement.node.name
    except Exception:
        passed = False
    entry = Evidence(
        subject_digest=announcement.digest,
        check="endpoint_reachable",
        outcome="pass" if passed else "fail",
        issuer=inspector.subject,
        observed_at=now,
        expires_at=now + timedelta(seconds=ttl_seconds),
        reference="urn:health-probe:" + digest([node_id, passed, now.isoformat()]),
    )
    service.observe(node_id, entry, inspector, now=now)
    return entry
