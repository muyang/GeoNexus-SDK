"""Atomic node-local budgets and idempotent settlement, separate from capacity scheduling."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from geonexus_core.geomcp.protocol import GeoMCPProtocolError

from .identity import CURRENT, WORKSPACE, InvocationContext, invocation, safe_child

QUOTA_EXCEEDED = 2010
_ACTIVE: ContextVar[NodeGovernance | None] = ContextVar("geonexus_active_governance", default=None)


@dataclass(frozen=True)
class TenantLimits:
    max_concurrent: int = 2
    daily_executions: int = 1000
    monthly_cpu_seconds: float = 3600
    estimated_cpu_seconds: float = 1.0
    max_output_bytes: int = 4 * 1024 * 1024
    requests_per_minute: int = 60

    def __post_init__(self):
        for name, value in asdict(self).items():
            if (
                isinstance(value, bool)
                or (
                    name
                    in {
                        "max_concurrent",
                        "daily_executions",
                        "max_output_bytes",
                        "requests_per_minute",
                    }
                    and type(value) is not int
                )
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError("Local limits and estimates must be positive and finite")


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class QuotaLedger:
    """Persistent single-node reference store. No automatic release of uncertain jobs."""

    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Quota accounting requires durable storage")
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Precreate before WAL initialization so journal/result files inherit owner-only access.
        import os

        descriptor = os.open(str(path), os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(descriptor)
        Path(path).chmod(0o600)
        with self.db() as db:
            db.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS reservations(
                tenant TEXT NOT NULL, request TEXT NOT NULL, subject TEXT NOT NULL,
                fingerprint TEXT NOT NULL, status TEXT NOT NULL, day TEXT NOT NULL,
                month TEXT NOT NULL, at REAL NOT NULL, estimate REAL NOT NULL,
                cpu REAL NOT NULL DEFAULT 0, output_bytes INTEGER NOT NULL DEFAULT 0,
                result TEXT, error TEXT, PRIMARY KEY(tenant,request));
              CREATE TABLE IF NOT EXISTS usage_events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL,
                request TEXT NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL, payload TEXT NOT NULL);
              CREATE INDEX IF NOT EXISTS reservations_tenant_time ON reservations(tenant,at);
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

    @staticmethod
    def event(db, context, request, kind, payload):
        db.execute(
            "INSERT INTO usage_events(tenant,request,kind,at,payload) VALUES (?,?,?,?,?)",
            (context.namespace, request, kind, time.time(), json.dumps(payload, allow_nan=False)),
        )

    def reserve(self, context, request, content_hash, limits, *, now=None):
        now = time.time() if now is None else now
        instant = datetime.fromtimestamp(now, timezone.utc)
        day, month = instant.strftime("%Y-%m-%d"), instant.strftime("%Y-%m")
        tenant = context.namespace
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM reservations WHERE tenant=? AND request=?", (tenant, request)
            ).fetchone()
            if existing:
                if (
                    existing["subject"] != context.subject
                    or existing["fingerprint"] != content_hash
                ):
                    raise GeoMCPProtocolError(2012, "Idempotency key belongs to another invocation")
                return dict(existing)
            active = db.execute(
                "SELECT count(*) FROM reservations WHERE tenant=? AND status='running'", (tenant,)
            ).fetchone()[0]
            daily = db.execute(
                "SELECT count(*) FROM reservations WHERE tenant=? AND day=?", (tenant, day)
            ).fetchone()[0]
            minute = db.execute(
                "SELECT count(*) FROM reservations WHERE tenant=? AND at>?", (tenant, now - 60)
            ).fetchone()[0]
            cpu = db.execute(
                "SELECT coalesce(sum(CASE WHEN status='running' THEN estimate ELSE cpu END),0) FROM reservations WHERE tenant=? AND month=?",
                (tenant, month),
            ).fetchone()[0]
            for name, used, maximum, extra in [
                ("max_concurrent", active, limits.max_concurrent, 1),
                ("daily_executions", daily, limits.daily_executions, 1),
                ("requests_per_minute", minute, limits.requests_per_minute, 1),
                (
                    "monthly_cpu_seconds",
                    cpu,
                    limits.monthly_cpu_seconds,
                    limits.estimated_cpu_seconds,
                ),
            ]:
                if used + extra > maximum:
                    raise GeoMCPProtocolError(
                        QUOTA_EXCEEDED,
                        "Node-local quota exceeded",
                        {
                            "limit": name,
                            "maximum": maximum,
                            "used": used,
                            "window": month
                            if name.startswith("monthly")
                            else day
                            if name.startswith("daily")
                            else "active"
                            if name == "max_concurrent"
                            else "60s",
                            "retry_after": 60,
                            "authority": "resource_owner",
                        },
                    )
            db.execute(
                "INSERT INTO reservations(tenant,request,subject,fingerprint,status,day,month,at,estimate) VALUES (?,?,?,?,'running',?,?,?,?)",
                (
                    tenant,
                    request,
                    context.subject,
                    content_hash,
                    day,
                    month,
                    now,
                    limits.estimated_cpu_seconds,
                ),
            )
            self.event(
                db,
                context,
                request,
                "reserved",
                {
                    "estimate_cpu_seconds": limits.estimated_cpu_seconds,
                    "policy_version": context.policy_version,
                },
            )
            return None

    def settle(
        self, context, request, *, cpu, output_bytes=0, result=None, error=None, reconciliation=None
    ):
        if not math.isfinite(cpu) or cpu < 0 or output_bytes < 0:
            raise ValueError("Usage must be finite and non-negative")
        if reconciliation is not None:
            if not isinstance(reconciliation, dict) or set(reconciliation) != {
                "operator",
                "reason",
                "evidence_digest",
            }:
                raise ValueError("Explicit operator, measured-usage evidence and reason required")
            if any(
                not isinstance(v, str) or not v.strip() or len(v) > 2000
                for v in reconciliation.values()
            ):
                raise ValueError("Invalid reconciliation evidence")
            digest = reconciliation["evidence_digest"]
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("Measured usage evidence digest required")
        encoded = json.dumps(result, allow_nan=False) if error is None else None
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM reservations WHERE tenant=? AND request=? AND subject=?",
                (context.namespace, request, context.subject),
            ).fetchone()
            if not row:
                raise PermissionError("Reservation unavailable")
            if row["status"] != "running":
                return dict(row)  # retries cannot bill twice or overwrite original result
            db.execute(
                "UPDATE reservations SET status=?,cpu=?,output_bytes=?,result=?,error=? WHERE tenant=? AND request=?",
                (
                    "failed" if error else "completed",
                    cpu,
                    output_bytes,
                    encoded,
                    error,
                    context.namespace,
                    request,
                ),
            )
            self.event(
                db,
                context,
                request,
                "settled",
                {
                    "cpu_seconds": cpu,
                    "output_bytes": output_bytes,
                    "failed": bool(error),
                    **({"reconciliation": reconciliation} if reconciliation else {}),
                },
            )
        with self.db() as db:
            value = dict(
                db.execute(
                    "SELECT * FROM reservations WHERE tenant=? AND request=?",
                    (context.namespace, request),
                ).fetchone()
            )
        value["result"] = json.loads(value["result"]) if value["result"] else None
        return value

    def result(self, context, request):
        context.require("geo:read-results")
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM reservations WHERE tenant=? AND request=? AND subject=?",
                (context.namespace, request, context.subject),
            ).fetchone()
        if not row:
            raise PermissionError("Result unavailable in this subject/tenant namespace")
        value = dict(row)
        value["result"] = json.loads(value["result"]) if value["result"] is not None else None
        return value

    def summary(self, context):
        context.require("geo:read-results")
        with self.db() as db:
            items = [
                dict(r)
                for r in db.execute(
                    "SELECT month,status,count(*) executions,sum(cpu) cpu_seconds,sum(output_bytes) output_bytes FROM reservations WHERE tenant=? GROUP BY month,status",
                    (context.namespace,),
                )
            ]
            pending = db.execute(
                "SELECT count(*) FROM reservations WHERE tenant=? AND status='running'",
                (context.namespace,),
            ).fetchone()[0]
        return {
            "authority": "resource_owner",
            "tenant": context.tenant,
            "usage": items,
            "unreconciled": pending,
        }


class NodeGovernance:
    """Shared admission for synchronous calls and authenticated async worker calls.

    Trusted in-process handlers are not OS sandboxes. thread_time measures only this
    Python thread; subprocess/GPU accounting requires an owner-supplied usage meter.
    """

    def __init__(self, ledger, workspace, *, limits=None, credentials=None, usage_meter=None):
        self.ledger = ledger
        self.root = Path(workspace).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.limits = limits or (lambda context: TenantLimits())
        self.credentials = credentials
        self.usage_meter = usage_meter

    def run(self, method, params, handler):
        if _ACTIVE.get() is self:
            return handler(params)
        context = CURRENT.get()
        if context is None:
            raise GeoMCPProtocolError(2011, "Authenticated node invocation context required")
        context.require("geo:execute")
        from dataclasses import is_dataclass

        payload = (
            params.model_dump(mode="json")
            if hasattr(params, "model_dump")
            else asdict(params)
            if is_dataclass(params) and not isinstance(params, type)
            else dict(params)
        )
        request = payload.get("request_id") or uuid4().hex
        if len(str(request)) > 200:
            raise ValueError("Request ID exceeds 200 characters")
        request = str(request)
        if hasattr(params, "request_id"):
            params.request_id = request
        payload["request_id"] = request

        def check_reference(value):
            if isinstance(value, dict):
                for item in value.values():
                    check_reference(item)
            elif isinstance(value, list):
                for item in value:
                    check_reference(item)
            elif (
                isinstance(value, str)
                and value
                and (value.startswith("/") or value.startswith("../"))
            ):
                target = (
                    Path(value).resolve()
                    if value.startswith("/")
                    else (self.root / context.namespace / value).resolve()
                )
                tenant_root = safe_child(self.root, context.namespace)
                if (
                    value.startswith("../") or target.is_relative_to(self.root)
                ) and not target.is_relative_to(tenant_root):
                    raise PermissionError("Cross-tenant workspace reference denied")

        check_reference(payload)
        limits = self.limits(context)
        cached = self.ledger.reserve(
            context, request, fingerprint({"method": method, "params": payload}), limits
        )
        if cached:
            if cached["status"] == "running":
                raise GeoMCPProtocolError(
                    2013,
                    "Invocation in progress or requires owner reconciliation",
                    {"request_id": request},
                )
            if cached["error"]:
                raise GeoMCPProtocolError(
                    2003,
                    "Previous invocation failed; use a new request ID after review",
                    {"request_id": request},
                )
            return json.loads(cached["result"])
        base = safe_child(self.root, context.namespace)
        path = safe_child(base, hashlib.sha256(request.encode()).hexdigest())
        try:
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
        except Exception:
            self.ledger.settle(context, request, cpu=0, error="workspace_unavailable")
            raise
        token = WORKSPACE.set(path)
        active_token = _ACTIVE.set(self)
        started = time.thread_time()
        meter = None
        if self.usage_meter:
            try:
                meter = self.usage_meter.start(context, request)
            except Exception:
                # The handler has not run; this can safely be closed with zero work.
                self.ledger.settle(context, request, cpu=0, error="meter_start_failed")
                _ACTIVE.reset(active_token)
                WORKSPACE.reset(token)
                raise
        try:
            failure = None
            result = None
            size = 0
            try:
                result = handler(params)
                size = len(json.dumps(result, allow_nan=False).encode())
                for artifact in path.rglob("*"):
                    if artifact.is_symlink():
                        raise PermissionError("Result workspace symlinks are not exportable")
                    if artifact.is_file():
                        size += artifact.stat().st_size
                if size > limits.max_output_bytes:
                    raise GeoMCPProtocolError(
                        QUOTA_EXCEEDED,
                        "Output exceeds node-local byte limit",
                        {
                            "limit": "max_output_bytes",
                            "used": size,
                            "maximum": limits.max_output_bytes,
                        },
                    )
            except Exception as error:
                failure = error
            try:
                cpu = (
                    self.usage_meter.finish(meter)
                    if self.usage_meter
                    else time.thread_time() - started
                )
                if type(cpu) not in (int, float) or not math.isfinite(cpu) or cpu < 0:
                    raise ValueError("Invalid usage meter observation")
            except Exception:
                # Never replace missing subprocess/GPU metering with cheaper thread time.
                # Preserve the reservation until its owner reconciles measured usage.
                with self.ledger.db() as db:
                    self.ledger.event(
                        db,
                        context,
                        request,
                        "reconciliation_required",
                        {"reason": "usage_meter_failed"},
                    )
                raise GeoMCPProtocolError(
                    2013, "Usage reconciliation required", {"request_id": request}
                ) from None
            self.ledger.settle(
                context,
                request,
                cpu=cpu,
                output_bytes=size,
                result=result,
                error="execution_failed" if failure else None,
            )
            if failure:
                raise failure
            return result
        finally:
            _ACTIVE.reset(active_token)
            WORKSPACE.reset(token)

    def worker(self, context: InvocationContext, execute):
        """Capture authenticated context at submit, explicitly restore it in worker.

        Never construct context from editable GeoTask.owner/tenant fields.
        ``execute`` is the same governed server.execute used by HTTP/MCP.
        """

        def run(params):
            with invocation(context):
                return execute(params)

        return run
