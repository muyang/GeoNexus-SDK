"""Evidence-based operations and controlled federation, with local policy authority.

Signatures attribute a bounded observation; neither a signature nor reviewer count
certifies science. Keys/organization membership are enrolled by the operator.
"""

from __future__ import annotations

import base64
import json
import math
import random
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from ..admission.models import Evidence, Principal


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def signed(payload, private_key):
    return {
        "payload": payload,
        "signature": base64.b64encode(private_key.sign(canonical(payload))).decode(),
    }


def fields(body, *, text=(), number=(), integer=()):
    if not isinstance(body, dict):
        raise ValueError("Object envelope required")
    for name in text:
        if not isinstance(body.get(name), str) or len(body[name]) > 4096:
            raise ValueError("Invalid text field: " + name)
    for name in number:
        value = body.get(name)
        if type(value) not in (int, float) or not math.isfinite(cast(float, value)):
            raise ValueError("Invalid numeric field: " + name)
    for name in integer:
        if type(body.get(name)) is not int or body[name] < 0:
            raise ValueError("Invalid integer field: " + name)


def verify(envelope, public_key):
    if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
        raise ValueError("Signed object envelope required")
    if set(envelope) != {"payload", "signature"}:
        raise ValueError("Invalid signed envelope")
    try:
        public_key.verify(
            base64.b64decode(envelope["signature"], validate=True), canonical(envelope["payload"])
        )
    except Exception:
        raise PermissionError("Signature validation failed") from None
    return envelope["payload"]


class FederationOperations:
    """Small persistent reference implementation; no global bans or quota allocation."""

    def __init__(
        self,
        path,
        *,
        registry_id,
        signing_key,
        reviewers=None,
        peer_keys=None,
        home_registries=None,
        daily_audits=100,
        admission=None,
        node_organizations=None,
        clock=time.time,
    ):
        if str(path) == ":memory:":
            raise ValueError("Persistent operations store required")
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Precreate before WAL initialization so journal/result files inherit owner-only access.
        import os

        descriptor = os.open(str(path), os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        Path(path).chmod(0o600)
        self.registry_id, self.signing_key = registry_id, signing_key
        self.reviewers = dict(reviewers or {})
        self.peer_keys = dict(peer_keys or {})
        self.home_registries = dict(home_registries or {})
        self.daily_audits = daily_audits
        self.admission = admission
        self.node_organizations = dict(node_organizations or {})
        self.clock = clock
        with self.db() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS op_evidence(digest TEXT PRIMARY KEY,payload TEXT NOT NULL,at REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS op_nodes(node TEXT PRIMARY KEY,owner TEXT NOT NULL,org TEXT NOT NULL,digest TEXT NOT NULL,revision INTEGER NOT NULL,expires REAL NOT NULL,lease_seq INTEGER NOT NULL DEFAULT 0,self_report TEXT NOT NULL DEFAULT '{}');
              CREATE TABLE IF NOT EXISTS op_cards(node TEXT NOT NULL,card TEXT NOT NULL,digest TEXT NOT NULL,revision INTEGER NOT NULL,refresh REAL NOT NULL,valid REAL NOT NULL,PRIMARY KEY(node,card));
              CREATE TABLE IF NOT EXISTS op_challenges(id TEXT PRIMARY KEY,node TEXT NOT NULL,card TEXT NOT NULL,digest TEXT NOT NULL,reviewer TEXT NOT NULL,check_name TEXT NOT NULL,issued REAL NOT NULL,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS op_receipts(id TEXT PRIMARY KEY,node TEXT NOT NULL,card TEXT NOT NULL,reviewer TEXT NOT NULL,org TEXT NOT NULL,check_name TEXT NOT NULL,outcome TEXT NOT NULL,expires REAL NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS op_receipt_decisions(receipt TEXT PRIMARY KEY,actor TEXT NOT NULL,reason TEXT NOT NULL,at REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS op_nonces(nonce TEXT PRIMARY KEY,expires REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS op_cases(id INTEGER PRIMARY KEY AUTOINCREMENT,node TEXT NOT NULL,card TEXT NOT NULL,opened_by TEXT NOT NULL,reason TEXT NOT NULL,state TEXT NOT NULL,resolved_by TEXT,appeal_by TEXT,appeal TEXT,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS op_actions(id INTEGER PRIMARY KEY AUTOINCREMENT,at REAL NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS op_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS op_imports(origin TEXT NOT NULL,seq INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(origin,seq));
              CREATE TABLE IF NOT EXISTS op_cursors(origin TEXT PRIMARY KEY,seq INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE IF NOT EXISTS op_tombstones(origin TEXT NOT NULL,node TEXT NOT NULL,card TEXT NOT NULL,revision INTEGER NOT NULL,digest TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(origin,node,card));
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def record_probe_evidence(self, layers):
        """Retain the exact bounded probe result, not arbitrary upstream bodies/secrets."""
        import hashlib

        if set(layers) != {"transport", "protocol", "bindings"} or any(
            type(v) is not bool for v in layers.values()
        ):
            raise ValueError("Only bounded boolean probe observations may be retained")
        payload = canonical(layers)
        digest = hashlib.sha256(payload).hexdigest()
        with self.db() as db:
            db.execute(
                "INSERT OR IGNORE INTO op_evidence VALUES (?,?,?)",
                (digest, payload.decode(), self.clock()),
            )
        return digest

    def evidence(self, digest, actor):
        actor.require("operations:read")
        with self.db() as db:
            row = db.execute("SELECT * FROM op_evidence WHERE digest=?", (digest,)).fetchone()
        if not row:
            raise KeyError("Evidence is held by the issuing reviewer")
        return {
            "digest": row["digest"],
            "observed_at": row["at"],
            "layers": json.loads(row["payload"]),
        }

    def _node(self, db, node):
        row = db.execute("SELECT * FROM op_nodes WHERE node=?", (node,)).fetchone()
        if not row:
            raise KeyError("Node not enrolled")
        return row

    def _action(self, db, actor, kind, payload):
        db.execute(
            "INSERT INTO op_actions(at,actor,kind,payload) VALUES (?,?,?,?)",
            (self.clock(), actor, kind, canonical(payload).decode()),
        )

    def track(self, declaration, owner_subject):
        """Host admission hook. Organization comes from verified operator enrollment."""
        node = declaration.node.node_id
        org = self.node_organizations.get(node)
        if not org:
            raise ValueError("Verified node organization must be enrolled by host")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM op_nodes WHERE node=?", (node,)).fetchone()
            if old and (
                old["owner"] != owner_subject
                or declaration.revision < old["revision"]
                or (declaration.digest != old["digest"] and declaration.revision <= old["revision"])
            ):
                raise ValueError("Owner or revision conflict")
            db.execute(
                "INSERT INTO op_nodes(node,owner,org,digest,revision,expires) VALUES (?,?,?,?,?,?) ON CONFLICT(node) DO UPDATE SET digest=excluded.digest,revision=excluded.revision,expires=excluded.expires",
                (
                    node,
                    owner_subject,
                    org,
                    declaration.digest,
                    declaration.revision,
                    declaration.expires_at.timestamp(),
                ),
            )
            ids = {r.resource_id for r in declaration.resources}
            prior = db.execute("SELECT * FROM op_cards WHERE node=?", (node,)).fetchall()
            for row in prior:
                if row["card"] not in ids:
                    self._tombstone(
                        db,
                        node,
                        row["card"],
                        declaration.revision,
                        row["digest"],
                        "removed_by_owner",
                    )
                    db.execute("DELETE FROM op_cards WHERE node=? AND card=?", (node, row["card"]))
            for resource in declaration.resources:
                # Operational freshness policy belongs here, never modifies published GeoCard.
                db.execute(
                    "INSERT INTO op_cards VALUES (?,?,?,?,?,?) ON CONFLICT(node,card) DO UPDATE SET digest=excluded.digest,revision=excluded.revision,refresh=excluded.refresh,valid=excluded.valid",
                    (
                        node,
                        resource.resource_id,
                        resource.digest,
                        declaration.revision,
                        self.clock() + 900,
                        declaration.expires_at.timestamp(),
                    ),
                )
            self._action(db, owner_subject, "tracked", {"node": node, "digest": declaration.digest})

    def heartbeat(self, node, body, actor):
        actor.require("nodes:heartbeat")
        fields(
            body,
            text=("manifest_digest", "status"),
            number=("issued_at", "expires_at"),
            integer=("sequence",),
        )
        if set(body) != {
            "manifest_digest",
            "sequence",
            "issued_at",
            "expires_at",
            "status",
        } or body["status"] not in {"available", "degraded", "unavailable"}:
            raise ValueError("Invalid heartbeat envelope")
        now = self.clock()
        if (
            type(body["sequence"]) is not int
            or not 0 <= now - body["issued_at"] <= 120
            or not now < body["expires_at"] <= now + 300
        ):
            raise ValueError("Stale/future heartbeat or lease exceeds 300 seconds")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._node(db, node)
            if row["owner"] != actor.subject:
                raise PermissionError("Only authenticated owner can self-report")
            if row["digest"] != body["manifest_digest"] or body["sequence"] <= row["lease_seq"]:
                raise ValueError("Stale snapshot or replayed heartbeat")
            db.execute(
                "UPDATE op_nodes SET lease_seq=?,self_report=? WHERE node=?",
                (body["sequence"], canonical(body).decode(), node),
            )
        return {"accepted": True, "source": "self_report", "independently_verified": False}

    def challenge(self, node, *, card="", check="endpoint_reachable", reviewer=None, actor):
        actor.require("operations:audit")
        fields({"node": node, "card": card, "check": check}, text=("node", "card", "check"))
        if check not in {
            "endpoint_reachable",
            "execution_verified",
            "contract_verified",
            "license_verified",
            "release_verified",
        }:
            raise ValueError("Unsupported independent check")
        now = self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._node(db, node)
            subject = row["digest"]
            if card:
                resource = db.execute(
                    "SELECT digest FROM op_cards WHERE node=? AND card=?", (node, card)
                ).fetchone()
                if not resource:
                    raise KeyError("Resource not enrolled")
                subject = resource["digest"]
            spent = db.execute(
                "SELECT count(*) FROM op_challenges WHERE issued>=?", (now - now % 86400,)
            ).fetchone()[0]
            if spent >= self.daily_audits:
                raise ValueError("Registry daily audit budget exhausted")
            eligible = [
                k
                for k, v in self.reviewers.items()
                if v["org"] != row["org"] and check in v["checks"] and v.get("enabled", True)
            ]
            # Even an admin cannot assign an unqualified or same-organization inspector.
            if reviewer is not None and reviewer not in eligible:
                raise PermissionError("Reviewer is not independently qualified for this check")
            if not eligible:
                raise ValueError("No independent reviewer available")
            if reviewer is None:
                organizations = sorted({self.reviewers[k]["org"] for k in eligible})
                organization = secrets.choice(organizations)
                reviewer = secrets.choice(
                    [k for k in eligible if self.reviewers[k]["org"] == organization]
                )
            nonce = secrets.token_hex(24)
            db.execute(
                "INSERT INTO op_challenges VALUES (?,?,?,?,?,?,?,?,0)",
                (nonce, node, card, subject, reviewer, check, now, now + 300),
            )
            self._action(
                db, actor.subject, "audit_assigned", {"challenge": nonce, "reviewer": reviewer}
            )
        return {
            "schema": "geonexus-review/1",
            "challenge": nonce,
            "registry": self.registry_id,
            "node": node,
            "card": card,
            "subject_digest": subject,
            "reviewer": reviewer,
            "check": check,
            "method_version": "1",
            "issued_at": now,
            "expires_at": now + 300,
        }

    def audit_sample(self, risks, *, actor, count=5, rng=None):
        """Half highest-risk, half random; cold nodes remain eligible. Budget is atomic."""
        actor.require("operations:audit")
        if not 1 <= count <= 100:
            raise ValueError("Sample size must be 1..100")
        with self.db() as db:
            nodes = [r["node"] for r in db.execute("SELECT node FROM op_nodes ORDER BY node")]
        ranked = sorted(nodes, key=lambda n: risks.get(n, 0), reverse=True)
        selected = ranked[: count // 2]
        remaining = [n for n in nodes if n not in selected]
        selected += (rng or random.SystemRandom()).sample(
            remaining, min(count - len(selected), len(remaining))
        )
        return [self.challenge(n, actor=actor) for n in selected]

    def receipt(self, envelope, actor):
        actor.require("operations:report")
        if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
            raise ValueError("Receipt object required")
        raw = envelope["payload"]
        fields(
            raw,
            text=(
                "schema",
                "challenge",
                "registry",
                "node",
                "card",
                "subject_digest",
                "reviewer",
                "check",
                "method_version",
                "outcome",
                "evidence_digest",
            ),
            number=("issued_at", "expires_at"),
        )
        reviewer = self.reviewers.get(raw.get("reviewer"))
        if (
            not reviewer
            or not reviewer.get("enabled", True)
            or actor.subject != raw.get("reviewer")
        ):
            raise PermissionError("Receipt issuer is not an authenticated enrolled reviewer")
        body = verify(envelope, reviewer["public_key"])
        expected = {
            "schema",
            "challenge",
            "registry",
            "node",
            "card",
            "subject_digest",
            "reviewer",
            "check",
            "method_version",
            "issued_at",
            "expires_at",
            "outcome",
            "evidence_digest",
        }
        if (
            set(body) != expected
            or body["schema"] != "geonexus-review/1"
            or body["outcome"] not in {"pass", "fail", "inconclusive"}
            or len(body["evidence_digest"]) != 64
            or any(x not in "0123456789abcdef" for x in body["evidence_digest"])
        ):
            raise ValueError("Malformed receipt")
        now = self.clock()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            challenge = db.execute(
                "SELECT * FROM op_challenges WHERE id=?", (body["challenge"],)
            ).fetchone()
            if not challenge or challenge["used"] or now >= challenge["expires"]:
                raise ValueError("Challenge expired, replayed or missing")
            row = self._node(db, body["node"])
            current = (
                row["digest"]
                if not body["card"]
                else db.execute(
                    "SELECT digest FROM op_cards WHERE node=? AND card=?",
                    (body["node"], body["card"]),
                ).fetchone()
            )
            if body["card"]:
                current = current["digest"] if current else None
            if (
                current != body["subject_digest"]
                or reviewer["org"] == row["org"]
                or body["check"] not in reviewer["checks"]
                or body["registry"] != self.registry_id
                or body["method_version"] != "1"
                or any(
                    body[k] != challenge[col]
                    for k, col in [
                        ("node", "node"),
                        ("card", "card"),
                        ("subject_digest", "digest"),
                        ("reviewer", "reviewer"),
                        ("check", "check_name"),
                    ]
                )
                or not challenge["issued"]
                <= body["issued_at"]
                <= now
                < body["expires_at"]
                <= challenge["expires"]
            ):
                raise ValueError(
                    "Receipt does not match current snapshot, challenge or time window"
                )
            db.execute("UPDATE op_challenges SET used=1 WHERE id=?", (body["challenge"],))
            db.execute(
                "INSERT INTO op_receipts VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    body["challenge"],
                    body["node"],
                    body["card"],
                    body["reviewer"],
                    reviewer["org"],
                    body["check"],
                    body["outcome"],
                    body["expires_at"],
                    canonical(envelope).decode(),
                ),
            )
            self._action(
                db,
                actor.subject,
                "receipt_accepted",
                {"challenge": body["challenge"], "outcome": body["outcome"]},
            )
        return {"accepted": True, "state": self.state(body["node"])}

    def state(self, node):
        now = self.clock()
        with self.db() as db:
            row = dict(self._node(db, node))
            report = json.loads(row.pop("self_report"))
            current = {
                "": row["digest"],
                **{
                    c["card"]: c["digest"]
                    for c in db.execute("SELECT card,digest FROM op_cards WHERE node=?", (node,))
                },
            }
            receipts = []
            for r in db.execute(
                "SELECT * FROM op_receipts WHERE node=? AND expires>?", (node, now)
            ):
                body = json.loads(r["payload"])["payload"]
                if body["subject_digest"] != current.get(r["card"]):
                    continue
                rejected = db.execute(
                    "SELECT * FROM op_receipt_decisions WHERE receipt=?", (r["id"],)
                ).fetchone()
                receipts.append(
                    {
                        k: r[k]
                        for k in [
                            "id",
                            "card",
                            "reviewer",
                            "org",
                            "check_name",
                            "outcome",
                            "expires",
                        ]
                    }
                    | {
                        "issued_at": body["issued_at"],
                        "evidence_digest": body["evidence_digest"],
                        "disposition": "rejected" if rejected else "accepted",
                    }
                )
            # Keep network perspectives; disagreement is explicit, not majority truth.
            outcomes: dict[tuple[str, str], set[str]] = {}
            for r in receipts:
                if r["disposition"] == "accepted":
                    outcomes.setdefault((r["card"], r["check_name"]), set()).add(r["outcome"])
            conflict = any({"pass", "fail"}.issubset(v) for v in outcomes.values())
            cases = [dict(r) for r in db.execute("SELECT * FROM op_cases WHERE node=?", (node,))]
            tombstones = [
                dict(r) for r in db.execute("SELECT * FROM op_tombstones WHERE node=?", (node,))
            ]
            cards = [
                {
                    **dict(r),
                    "freshness": "stale"
                    if now >= r["valid"]
                    else "due"
                    if now >= r["refresh"]
                    else "fresh",
                }
                for r in db.execute("SELECT * FROM op_cards WHERE node=?", (node,))
            ]
        return {
            "node": node,
            "manifest_digest": row["digest"],
            "lease": "expired" if row["expires"] <= now else "active",
            "self_report": {
                **report,
                "fresh": bool(report and report["expires_at"] > now),
                "independently_verified": False,
            },
            "review_status": "conflicting"
            if conflict
            else "observed"
            if receipts
            else "unverified",
            "receipts": receipts,
            "cards": cards,
            "cases": cases,
            "tombstones": tombstones,
            "authority": self.registry_id,
        }

    def blockers(self, node, card=""):
        state = self.state(node)
        reasons = []
        if state["lease"] == "expired":
            reasons.append("announcement_expired")
        if any(
            c["card"] in {"", card} and c["state"] in {"open", "appealed", "upheld"}
            for c in state["cases"]
        ):
            reasons.append("local_quarantine")
        for tombstone in state["tombstones"]:
            if tombstone["card"] in {"", card}:
                # Explicit withdrawal is sticky until higher revision + fresh independent review.
                reasons.append("withdrawn")
        relevant = [
            r
            for r in state["receipts"]
            if r["card"] in {"", card} and r["disposition"] == "accepted"
        ]
        if any(r["outcome"] == "fail" for r in relevant):
            reasons.append("independent_check_failed")
        if state["review_status"] == "conflicting":
            reasons.append("review_conflict")
        if card and any(c["card"] == card and c["freshness"] == "stale" for c in state["cards"]):
            reasons.append("card_stale")
        return sorted(set(reasons))

    def publish_evidence(self, node, receipt_id, actor):
        """Explicit local endorsement, never auto-approve or auto-close remediation."""
        actor.require("operations:endorse")
        fields({"node": node, "receipt_id": receipt_id}, text=("node", "receipt_id"))
        if not self.admission:
            raise ValueError("Admission integration not configured")
        with self.db() as db:
            receipt = db.execute(
                "SELECT * FROM op_receipts WHERE id=? AND node=?", (receipt_id, node)
            ).fetchone()
        if not receipt or actor.subject == receipt["reviewer"]:
            raise PermissionError("An independent endorser is required")
        body = json.loads(receipt["payload"])["payload"]
        if not any(
            r["id"] == receipt_id and r["disposition"] == "accepted"
            for r in self.state(node)["receipts"]
        ):
            raise ValueError("Receipt expired, superseded or rejected")
        if self.state(node)["review_status"] == "conflicting":
            raise ValueError("Conflicting receipts need resolution before endorsement")
        from datetime import datetime, timezone

        evidence = Evidence(
            issuer=body["reviewer"],
            subject_digest=body["subject_digest"],
            observed_at=datetime.fromtimestamp(body["issued_at"], timezone.utc),
            expires_at=datetime.fromtimestamp(body["expires_at"], timezone.utc),
            check=body["check"],
            outcome="unknown" if body["outcome"] == "inconclusive" else body["outcome"],
            reference="signed-review:" + receipt_id,
        )
        # Admission still validates trusted issuer/current digest; authenticated delegation is host-side.
        return self.admission.observe(
            node,
            evidence,
            Principal(subject=body["reviewer"], scopes=frozenset({"observations:write"})),
        )

    def adjudicate(self, receipt_id, note, actor):
        actor.require("operations:resolve")
        fields({"receipt_id": receipt_id, "note": note}, text=("receipt_id", "note"))
        if not note.strip() or len(note) > 2000:
            raise ValueError("Evidence-based decision reason required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM op_receipts WHERE id=?", (receipt_id,)).fetchone()
            if not row or actor.subject in {row["reviewer"], self._node(db, row["node"])["owner"]}:
                raise PermissionError("Independent conflict decision maker required")
            db.execute(
                "INSERT INTO op_receipt_decisions VALUES (?,?,?,?)",
                (receipt_id, actor.subject, note, self.clock()),
            )
            self._action(
                db,
                actor.subject,
                "receipt_rejected_locally",
                {"receipt": receipt_id, "reason": note},
            )

    def open_case(self, node, card, reason, actor):
        actor.require("operations:moderate")
        fields({"node": node, "card": card, "reason": reason}, text=("node", "card", "reason"))
        if not reason.strip() or len(reason) > 2000:
            raise ValueError("A bounded evidence-based reason is required")
        with self.db() as db:
            self._node(db, node)
            cur = db.execute(
                "INSERT INTO op_cases(node,card,opened_by,reason,state,created) VALUES (?,?,?,?,'open',?)",
                (node, card, actor.subject, reason, self.clock()),
            )
            self._action(
                db,
                actor.subject,
                "quarantined",
                {"case": cur.lastrowid, "node": node, "card": card, "reason": reason},
            )
            return cur.lastrowid

    def appeal(self, case, note, actor):
        actor.require("nodes:appeal")
        fields({"note": note}, text=("note",))
        if not note.strip() or len(note) > 2000:
            raise ValueError("Appeal evidence/reason required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM op_cases WHERE id=?", (case,)).fetchone()
            if not row or self._node(db, row["node"])["owner"] != actor.subject:
                raise PermissionError("Only owner can appeal this local case")
            if row["state"] != "open":
                raise ValueError("Case is not open")
            db.execute(
                "UPDATE op_cases SET state='appealed',appeal_by=?,appeal=? WHERE id=?",
                (actor.subject, note, case),
            )
            self._action(db, actor.subject, "appealed", {"case": case})

    def resolve_case(self, case, *, restore, note, actor):
        actor.require("operations:resolve")
        fields({"note": note}, text=("note",))
        if not note.strip() or len(note) > 2000:
            raise ValueError("Decision reason required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM op_cases WHERE id=?", (case,)).fetchone()
            if not row or row["state"] not in {"open", "appealed", "upheld"}:
                raise ValueError("Case unavailable")
            owner = self._node(db, row["node"])
            if actor.subject in {owner["owner"], row["opened_by"], row["appeal_by"]}:
                raise PermissionError("Independent decision maker required")
            if restore:
                relevant = [
                    r
                    for r in self.state(row["node"])["receipts"]
                    if r["card"] in {"", row["card"]} and r["disposition"] == "accepted"
                ]
                good = any(
                    r["outcome"] == "pass" and r["issued_at"] >= row["created"] for r in relevant
                )
                bad = any(r["outcome"] == "fail" for r in relevant)
                if not good or bad:
                    raise ValueError(
                        "Restoration requires fresh independent proof without unresolved failure"
                    )
            db.execute(
                "UPDATE op_cases SET state=?,resolved_by=? WHERE id=?",
                ("restored" if restore else "upheld", actor.subject, case),
            )
            self._action(
                db,
                actor.subject,
                "case_resolved",
                {"case": case, "restore": restore, "reason": note},
            )

    def _tombstone(self, db, node, card, revision, content_digest, reason):
        db.execute(
            "INSERT INTO op_tombstones VALUES (?,?,?,?,?,?) ON CONFLICT(origin,node,card) DO UPDATE SET revision=max(revision,excluded.revision),digest=excluded.digest,reason=excluded.reason",
            (self.registry_id, node, card, revision, content_digest, reason),
        )
        self._event(
            db,
            {
                "action": "withdraw",
                "node": node,
                "card": card,
                "revision": revision,
                "digest": content_digest,
                "reason": reason,
            },
        )

    def _event(self, db, body):
        cursor = db.execute("INSERT INTO op_events(payload) VALUES ('{}')")
        payload = {
            **body,
            "schema": "geonexus-federation/1",
            "origin": self.registry_id,
            "seq": cursor.lastrowid,
            "issued_at": self.clock(),
        }
        db.execute(
            "UPDATE op_events SET payload=? WHERE seq=?",
            (canonical(signed(payload, self.signing_key)).decode(), cursor.lastrowid),
        )

    def withdraw(self, node, card, reason, actor):
        actor.require("nodes:withdraw")
        fields({"node": node, "card": card, "reason": reason}, text=("node", "card", "reason"))
        if not reason.strip() or len(reason) > 500:
            raise ValueError("Withdrawal reason required")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._node(db, node)
            if row["owner"] != actor.subject:
                raise PermissionError("Only owner withdraws; local moderation uses cases")
            subject = row["digest"]
            if card:
                resource = db.execute(
                    "SELECT * FROM op_cards WHERE node=? AND card=?", (node, card)
                ).fetchone()
                if not resource:
                    raise KeyError("Resource not enrolled")
                subject = resource["digest"]
            self._tombstone(db, node, card, row["revision"], subject, reason)

    def reinstate(self, node, card, note, actor):
        actor.require("operations:resolve")
        fields({"node": node, "card": card, "note": note}, text=("node", "card", "note"))
        if not note.strip() or len(note) > 500:
            raise ValueError("Reinstatement reason required")
        state = self.state(node)
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._node(db, node)
            if row["owner"] == actor.subject:
                raise PermissionError("Owner cannot reinstate own withdrawn resource")
            tomb = db.execute(
                "SELECT * FROM op_tombstones WHERE origin=? AND node=? AND card=?",
                (self.registry_id, node, card),
            ).fetchone()
            good = any(
                r["outcome"] == "pass" and r["disposition"] == "accepted" and r["card"] == card
                for r in state["receipts"]
            )
            if (
                not tomb
                or row["revision"] <= tomb["revision"]
                or not good
                or state["review_status"] == "conflicting"
            ):
                raise ValueError("Higher revision and current independent review required")
            db.execute(
                "DELETE FROM op_tombstones WHERE origin=? AND node=? AND card=?",
                (self.registry_id, node, card),
            )
            subject = (
                row["digest"]
                if not card
                else db.execute(
                    "SELECT digest FROM op_cards WHERE node=? AND card=?", (node, card)
                ).fetchone()["digest"]
            )
            self._event(
                db,
                {
                    "action": "reinstate",
                    "node": node,
                    "card": card,
                    "revision": row["revision"],
                    "digest": subject,
                    "reason": note,
                },
            )
            self._action(
                db,
                actor.subject,
                "reinstated_locally",
                {"node": node, "card": card, "reason": note},
            )

    def changes(self, after=0, limit=100):
        if after < 0 or not 1 <= limit <= 100:
            raise ValueError("Invalid subscription window")
        with self.db() as db:
            rows = db.execute(
                "SELECT seq,payload FROM op_events WHERE seq>? ORDER BY seq LIMIT ?", (after, limit)
            ).fetchall()
        return {
            "origin": self.registry_id,
            "items": [json.loads(r["payload"]) for r in rows],
            "cursor": rows[-1]["seq"] if rows else after,
        }

    def consume(self, origin, batch, actor):
        actor.require("operations:sync")
        fields(batch, text=("origin",), integer=("cursor",))
        if not isinstance(batch.get("items"), list):
            raise ValueError("Subscription items must be an array")
        if (
            origin not in self.peer_keys
            or batch.get("origin") != origin
            or len(batch.get("items", [])) > 100
        ):
            raise PermissionError("Peer registry is not enrolled")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT seq FROM op_cursors WHERE origin=?", (origin,)).fetchone()
            cursor = row["seq"] if row else 0
            for envelope in batch["items"]:
                body = verify(envelope, self.peer_keys[origin])
                fields(
                    body,
                    text=("action", "node", "card", "digest", "reason", "schema", "origin"),
                    number=("issued_at",),
                    integer=("revision", "seq"),
                )
                if (
                    set(body)
                    != {
                        "action",
                        "node",
                        "card",
                        "revision",
                        "digest",
                        "reason",
                        "schema",
                        "origin",
                        "seq",
                        "issued_at",
                    }
                    or body["origin"] != origin
                    or body["schema"] != "geonexus-federation/1"
                    or body["action"] not in {"withdraw", "reinstate"}
                    or body["issued_at"] > self.clock() + 60
                ):
                    raise ValueError("Invalid federation event")
                if self.home_registries.get(body["node"]) != origin:
                    raise PermissionError("Peer cannot withdraw another origin namespace")
                if body["seq"] <= cursor:
                    previous = db.execute(
                        "SELECT payload FROM op_imports WHERE origin=? AND seq=?",
                        (origin, body["seq"]),
                    ).fetchone()
                    if not previous or json.loads(previous["payload"]) != envelope:
                        raise ValueError("Conflicting replay")
                    continue
                if body["seq"] != cursor + 1:
                    raise ValueError("Subscription gap; obtain complete signed checkpoint")
                old = db.execute(
                    "SELECT revision FROM op_tombstones WHERE origin=? AND node=? AND card=?",
                    (origin, body["node"], body["card"]),
                ).fetchone()
                if body["action"] == "reinstate":
                    if old and body["revision"] <= old["revision"]:
                        raise ValueError("Reinstatement must advance revision")
                    db.execute(
                        "DELETE FROM op_tombstones WHERE origin=? AND node=? AND card=?",
                        (origin, body["node"], body["card"]),
                    )
                elif not old or body["revision"] >= old["revision"]:
                    db.execute(
                        "INSERT OR REPLACE INTO op_tombstones VALUES (?,?,?,?,?,?)",
                        (
                            origin,
                            body["node"],
                            body["card"],
                            body["revision"],
                            body["digest"],
                            body["reason"],
                        ),
                    )
                db.execute(
                    "INSERT INTO op_imports VALUES (?,?,?)",
                    (origin, body["seq"], canonical(envelope).decode()),
                )
                cursor = body["seq"]
            if batch.get("cursor") != cursor:
                raise ValueError("Subscription cursor does not match signed events")
            db.execute("INSERT OR REPLACE INTO op_cursors VALUES (?,?)", (origin, cursor))
        return {
            "origin": origin,
            "cursor": cursor,
            "policy": "local; withdrawal imported, approval never imported",
        }
