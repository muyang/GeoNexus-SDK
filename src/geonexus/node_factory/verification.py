"""Bounded explicit verification -> automatic reassessment -> remediation tasks."""

from __future__ import annotations

from ..remediation import diagnose
from .probes import probe_health, probe_resource


class NodeVerifier:
    def __init__(self, service, inspector, client_factory, *, max_probes=10):
        if not 1 <= max_probes <= 100:
            raise ValueError("Probe budget out of bounds")
        self.service, self.inspector, self.client_factory, self.max_probes = (
            service,
            inspector,
            client_factory,
            max_probes,
        )

    def run(self, node_id, samples: dict, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("Explicit verification authorization required")
        if len(samples) > self.max_probes:
            raise ValueError("Probe budget exceeded")
        declaration = self.service.declaration(node_id, self.inspector)
        from ..admission import NodeDeclaration

        node = NodeDeclaration.model_validate(declaration["announcement"]["node"])
        known = {r["card"]["id"]: r for r in declaration["announcement"]["resources"]}
        if any(rid not in known or not known[rid].get("binding") for rid in samples):
            raise ValueError("Probe plan must reference known executable resources")
        report = {}
        with self.client_factory(node) as client:
            health = probe_health(self.service, node_id, self.inspector, client)
            if health.outcome == "pass":
                for rid, params in samples.items():
                    report[rid] = probe_resource(
                        self.service, node_id, rid, self.inspector, client, params, authorized=True
                    )
        document = self.service.assessment_document(node_id, self.inspector)
        return {
            "health": health.model_dump(mode="json"),
            "probes": report,
            "assessment": document,
            "remediation": diagnose(document["snapshot"], document),
            "not_probed": [rid for rid in known if rid not in report],
            "approval": "not_granted",
        }
