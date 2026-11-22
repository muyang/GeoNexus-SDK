"""One assessment envelope for governance APIs, offline tools and remediation."""

from __future__ import annotations

from .models import NodeAnnouncement, digest
from .rating import contract_issue


def discovery_snapshot(announcement: NodeAnnouncement) -> dict:
    return {
        "manifest_digest": announcement.digest,
        "result": {
            "geocards": [r.card for r in announcement.resources],
            "skills": [
                {
                    "name": r.binding.tool,
                    "geocard_id": r.resource_id,
                    "input_schema": r.binding.input_schema,
                    "output_schema": r.binding.output_schema,
                }
                for r in announcement.resources
                if r.binding
            ],
        },
    }


def assessment_document(announcement: NodeAnnouncement, report: dict) -> dict:
    if report.get("manifest_digest") != announcement.digest:
        raise ValueError("Assessment and declaration differ")
    rated = report.get("resources", {})
    if set(rated) != {r.resource_id for r in announcement.resources}:
        raise ValueError("Assessment inventory differs")
    if any(rated[r.resource_id]["subject_digest"] != r.digest for r in announcement.resources):
        raise ValueError("Assessment resource version differs")
    snapshot = discovery_snapshot(announcement)

    def states(resource):
        checks = report["resources"][resource.resource_id]["observed_checks"]
        return {
            "contract": "invalid"
            if contract_issue(resource)
            or (resource.binding and resource.binding.output_schema is None)
            else "schema_valid"
            if resource.binding
            else "catalog_only",
            "execution": checks.get("execution_verified", "unknown"),
            "scientific_validation": checks.get("scientific_validation", "unknown"),
            "reproducibility": checks.get("reproducibility", "unknown"),
            "license": checks.get("license_verified", "unknown"),
            "release": checks.get("release_verified", "unknown"),
        }

    return {
        "schema_version": "node-assessment/1.0",
        **({"operations": report["operations"]} if "operations" in report else {}),
        "node_id": announcement.node.node_id,
        "node_declaration": announcement.node.model_dump(mode="json"),
        "manifest_digest": announcement.digest,
        "source_snapshot_digest": digest(snapshot),
        "policy_version": report["policy_version"],
        "snapshot": snapshot,
        "node": report["node"],
        "resources": [
            {
                "id": r.resource_id,
                "type": r.card["type"],
                "name": r.card["name"],
                "declaration": r.model_dump(mode="json"),
                "rating": rated[r.resource_id],
                "states": states(r),
            }
            for r in announcement.resources
        ],
        "notice": "Historical evidence is not automatically renewed or authenticated by import.",
    }
