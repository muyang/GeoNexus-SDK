"""Append-audited remediation state; only independent verified evidence can close."""

from __future__ import annotations

import json
import sqlite3
from typing import cast

from ..admission.models import NodeAnnouncement, ToolBinding, digest, utcnow
from .toolkit import diagnose

CHECKS = {
    "operations_reconciliation_required": {"endpoint_reachable"},
    "execution_schema_invalid": {"contract_verified", "execution_verified"},
    "binding_schema_missing": {"contract_verified", "execution_verified"},
    "license_unknown": {"license_verified"},
    "release_version_unknown": {"release_verified"},
    "data_access_missing": {"data_access"},
    "target_period_missing": {"data_coverage"},
    "model_contract_unverified": {"execution_verified", "contract_verified"},
    "capacity_unverified": {"compute_verified"},
    "scientific_replay_required": {"scientific_validation", "reproducibility"},
}


class RepairJournal:
    def __init__(self, path, service):
        self.path, self.service = str(path), service
        with sqlite3.connect(self.path) as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS issues
              (id TEXT PRIMARY KEY,node TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL,digest TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS events
              (id INTEGER PRIMARY KEY,issue TEXT NOT NULL,actor TEXT NOT NULL,event TEXT NOT NULL,at TEXT NOT NULL,note TEXT NOT NULL);""")
            db.execute(
                "CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY,issue TEXT NOT NULL,manifest TEXT NOT NULL,actor TEXT NOT NULL,payload TEXT NOT NULL)"
            )

    def propose(self, node_id, issue_id, actor, proposal, *, now=None):
        from ..admission.assessment import discovery_snapshot

        owner = self.service.own_declaration(node_id, actor)
        announcement = NodeAnnouncement.model_validate(owner["announcement"])
        snapshot = discovery_snapshot(announcement)
        if proposal.get("source_snapshot_digest") != digest(snapshot):
            raise ValueError("Proposal belongs to a different source snapshot")
        binding = ToolBinding.model_validate(proposal["candidate_binding"])
        skill = next((s for s in snapshot["result"]["skills"] if s["name"] == binding.tool), None)
        if skill is None or proposal.get("source_binding_digest") != digest(skill):
            raise ValueError("Proposal source binding differs")
        payload = json.dumps(proposal, allow_nan=False)
        if len(payload.encode()) > 2_000_000:
            raise ValueError("Proposal exceeds budget")
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT payload FROM issues WHERE id=? AND node=?", (issue_id, node_id)
            ).fetchone()
            if row is None:
                raise KeyError("Unknown issue")
            finding = json.loads(row[0])
            if finding["subject"] not in {skill["geocard_id"], binding.tool}:
                raise ValueError("Proposal does not address this resource")
            if finding["code"] not in {
                "execution_schema_invalid",
                "binding_schema_missing",
                "verification_failed",
                "model_contract_unverified",
            }:
                raise ValueError(
                    "Binding proposal cannot resolve non-contract evidence requirements"
                )
            db.execute(
                "INSERT INTO proposals(issue,manifest,actor,payload) VALUES (?,?,?,?)",
                (issue_id, announcement.digest, actor.subject, payload),
            )
            db.execute("UPDATE issues SET status='proposed' WHERE id=?", (issue_id,))
            db.execute(
                "INSERT INTO events(issue,actor,event,at,note) VALUES (?,?,?,?,?)",
                (
                    issue_id,
                    actor.subject,
                    "proposed",
                    (now or utcnow()).isoformat(),
                    digest(proposal),
                ),
            )
        return {
            "issue_id": issue_id,
            "status": "proposed",
            "approval": "not_granted",
            "deployed": False,
        }

    def refresh(self, node_id, actor, *, now=None):
        document = self.service.assessment_document(node_id, actor, now=now)
        diagnosis = diagnose(document["snapshot"], document)
        with sqlite3.connect(self.path) as db:
            for issue_id, payload, closed_digest in db.execute(
                "SELECT id,payload,digest FROM issues WHERE node=? AND status='closed'", (node_id,)
            ).fetchall():
                finding = json.loads(payload)
                resource = next(
                    (
                        r
                        for r in document["resources"]
                        if r["id"] == finding["subject"]
                        or (r["declaration"].get("binding") or {}).get("tool") == finding["subject"]
                    ),
                    None,
                )
                is_node = finding.get("scope") == "node"
                checks = (
                    self.service.evidence_status(
                        node_id, document["node"]["subject_digest"], actor, now=now
                    )
                    if is_node
                    else self.service.evidence_status(
                        node_id, resource["rating"]["subject_digest"], actor, now=now
                    )
                    if resource
                    else {}
                )
                required = (
                    {finding["check"]}
                    if finding["code"]
                    in {
                        "verification_failed",
                        "node_verification_failed",
                        "node_reachability_unverified",
                        "node_lease_expired",
                    }
                    else CHECKS.get(finding["code"], set())
                )
                if (
                    closed_digest != document["manifest_digest"]
                    or not required
                    or not all(checks.get(k) == "pass" for k in required)
                ):
                    db.execute(
                        "UPDATE issues SET status='needs_retest',digest=? WHERE id=?",
                        (document["manifest_digest"], issue_id),
                    )
                    db.execute(
                        "INSERT INTO events(issue,actor,event,at,note) VALUES (?,?,?,?,?)",
                        (
                            issue_id,
                            actor.subject,
                            "needs_retest",
                            (now or utcnow()).isoformat(),
                            "Revision or acceptance evidence changed/expired",
                        ),
                    )
            for finding in diagnosis["findings"]:
                identity = digest(
                    [node_id, finding["code"], finding["subject"], finding.get("direction")]
                )
                previous = db.execute(
                    "SELECT status FROM issues WHERE id=?", (identity,)
                ).fetchone()
                state = "open" if not previous or previous[0] == "closed" else previous[0]
                db.execute(
                    "INSERT OR REPLACE INTO issues VALUES (?,?,?,?,?)",
                    (identity, node_id, json.dumps(finding), state, document["manifest_digest"]),
                )
                db.execute(
                    "INSERT INTO events(issue,actor,event,at,note) VALUES (?,?,?,?,?)",
                    (
                        identity,
                        actor.subject,
                        "diagnosed",
                        (now or utcnow()).isoformat(),
                        document["manifest_digest"],
                    ),
                )
        return self.items(node_id, actor)

    def items(self, node_id, actor):
        actor.require("nodes:review")
        with sqlite3.connect(self.path) as db:
            return [
                {
                    "issue_id": row[0],
                    "finding": json.loads(row[1]),
                    "status": row[2],
                    "manifest_digest": row[3],
                }
                for row in db.execute(
                    "SELECT id,payload,status,digest FROM issues WHERE node=? ORDER BY id",
                    (node_id,),
                )
            ]

    def close(self, node_id, issue_id, reviewer, *, note, now=None):
        reviewer.require("nodes:review")
        snapshot = self.service.declaration(node_id, reviewer)
        if snapshot["submitted_by"] == reviewer.subject:
            raise PermissionError("Publisher cannot close its own remediation issue")
        if not note.strip():
            raise ValueError("Closure needs a review note")
        document = self.service.assessment_document(node_id, reviewer, now=now)
        diagnosis = diagnose(document["snapshot"], document)
        with sqlite3.connect(self.path) as db:
            row = db.execute(
                "SELECT payload FROM issues WHERE id=? AND node=?", (issue_id, node_id)
            ).fetchone()
            if row is None:
                raise KeyError("Unknown issue")
            finding = json.loads(row[0])
            for current in diagnosis["findings"]:
                if (
                    digest([node_id, current["code"], current["subject"], current.get("direction")])
                    == issue_id
                ):
                    raise ValueError("Finding still exists in the current revision")
            resource = next(
                (
                    r
                    for r in document["resources"]
                    if r["id"] == finding["subject"]
                    or (r["declaration"].get("binding") or {}).get("tool") == finding["subject"]
                ),
                None,
            )
            is_node = finding.get("scope") == "node" and finding["subject"] == node_id
            if resource is None and not is_node:
                raise ValueError("Removing or renaming a resource is not proof of repair")
            required = (
                {finding["check"]}
                if finding["code"]
                in {
                    "verification_failed",
                    "node_verification_failed",
                    "node_reachability_unverified",
                    "node_lease_expired",
                }
                else CHECKS.get(finding["code"])
            )
            if not required:
                raise ValueError("This issue needs a host-specific acceptance adapter")
            checks = self.service.evidence_status(
                node_id,
                document["node"]["subject_digest"]
                if is_node
                else cast(dict, resource)["rating"]["subject_digest"],
                reviewer,
                now=now,
            )
            if not all(checks.get(name) == "pass" for name in required):
                raise ValueError("Fresh independent acceptance evidence is missing")
            db.execute(
                "UPDATE issues SET status='closed',digest=? WHERE id=?",
                (document["manifest_digest"], issue_id),
            )
            db.execute(
                "INSERT INTO events(issue,actor,event,at,note) VALUES (?,?,?,?,?)",
                (issue_id, reviewer.subject, "closed", (now or utcnow()).isoformat(), note),
            )
        return self.items(node_id, reviewer)

    def history(self, issue_id, actor):
        actor.require("nodes:review")
        with sqlite3.connect(self.path) as db:
            return db.execute(
                "SELECT actor,event,at,note FROM events WHERE issue=? ORDER BY id", (issue_id,)
            ).fetchall()
