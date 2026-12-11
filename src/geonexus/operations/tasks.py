"""Authenticated GeoTask adapter reusing LocalBackend and the same node execute gate."""

import json
from dataclasses import asdict

from geonexus_core.geomcp.models import ExecuteParams

from ..geotask.backend import LocalBackend
from .identity import InvocationContext, invocation
from .quota import fingerprint


class NodeTaskBackend(LocalBackend):
    def __init__(self, server, *, revalidate, max_workers=4):
        if server.governance is None:
            raise ValueError("A governed node is required")
        self.server, self.revalidate = server, revalidate
        self.ledger = server.governance.ledger
        with self.ledger.db() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS task_identities(task TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, identity TEXT NOT NULL)"
            )
        super().__init__({"governed-node": self._execute}, max_workers=max_workers)

    def authorize(self, task, identity):
        """Called by authenticated submission boundary, never using body tenant fields."""
        identity.require("geo:execute")
        # Owner/tenant labels are set by the server, preventing fairness impersonation.
        task.owner, task.tenant = identity.subject, identity.namespace
        payload = asdict(identity)
        payload["scopes"] = sorted(identity.scopes)
        with self.ledger.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT * FROM task_identities WHERE task=?", (task.task_id,)
            ).fetchone()
            content = fingerprint(task.spec)
            if old and (old["fingerprint"] != content or json.loads(old["identity"]) != payload):
                raise PermissionError("Task identity or specification already bound")
            db.execute(
                "INSERT OR IGNORE INTO task_identities VALUES (?,?,?)",
                (task.task_id, content, json.dumps(payload)),
            )

    def _handler_for(self, task):
        return self._execute  # host mapping determines execution, not a caller-selected handler

    def _execute(self, task, ctx):
        with self.ledger.db() as db:
            row = db.execute(
                "SELECT * FROM task_identities WHERE task=?", (task.task_id,)
            ).fetchone()
        if not row or row["fingerprint"] != fingerprint(task.spec):
            raise PermissionError("Task lacks authenticated immutable submission")
        data = json.loads(row["identity"])
        data["scopes"] = frozenset(data["scopes"])
        identity = InvocationContext(**data)
        if not self.revalidate(identity):
            raise PermissionError("Task execution identity expired or revoked")
        if ctx.should_cancel():
            return {"status": "cancelled_before_execution"}
        params = ExecuteParams(**{**task.spec, "request_id": task.task_id})
        with invocation(identity):
            return self.server.execute(params)
