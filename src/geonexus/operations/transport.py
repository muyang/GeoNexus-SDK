"""Host-authenticated operations endpoints; privileged publication remains explicit."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import re
import time

from ..admission.models import Principal


class GatewayIdentity:
    """Pinned Platform gateway, signed method/path/body/actor/time/nonce assertions.

    Gateway scopes are explicitly constrained by the sovereign operations host.
    Browser/user tokens are never sent here. RuoYi remains identity authority.
    """

    def __init__(self, service, key, scopes):
        if len(key) < 32:
            raise ValueError("Gateway signing key must be at least 32 characters")
        self.service, self.key, self.scopes = service, key, frozenset(scopes)

    async def __call__(self, request):
        headers = request.headers
        actor = headers.get("x-geo-ops-actor", "")
        stamp = headers.get("x-geo-ops-time", "")
        nonce = headers.get("x-geo-ops-nonce", "")
        try:
            valid = abs(time.time() - int(stamp)) <= 60
        except ValueError:
            valid = False
        if (
            not valid
            or not re.fullmatch(r"ruoyi:[0-9]{1,20}", actor)
            or not re.fullmatch(r"[a-f0-9]{32}", nonce)
        ):
            raise PermissionError("Invalid Platform identity assertion")
        message = "\n".join(
            [
                stamp,
                nonce,
                request.method,
                request.url.path,
                actor,
                hashlib.sha256(await request.body()).hexdigest(),
            ]
        )
        expected = hmac.new(self.key.encode(), message.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, headers.get("x-geo-ops-signature", "")):
            raise PermissionError("Platform identity signature failed")
        with self.service.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM op_nonces WHERE expires<?", (time.time(),))
            try:
                db.execute("INSERT INTO op_nonces VALUES (?,?)", (nonce, time.time() + 120))
            except Exception:
                raise PermissionError("Platform request replayed") from None
        return Principal(subject=actor, scopes=self.scopes)


def create_operations_app(service, authenticate, *, journal=None, workers=()):
    import asyncio
    from contextlib import asynccontextmanager, suppress

    from fastapi import Depends, FastAPI, HTTPException, Request
    from fastapi.responses import JSONResponse

    @asynccontextmanager
    async def lifespan(app):
        async def refresh():
            while True:
                for worker in workers:
                    await asyncio.to_thread(worker.tick)
                await asyncio.sleep(2)

        task = asyncio.create_task(refresh()) if workers else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="GeoNode federated operations", version="0.1", lifespan=lifespan)

    @app.middleware("http")
    async def body_limit(request, call_next):
        # Also bound chunked bodies; never rely solely on Content-Length.
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 512 * 1024:
                return JSONResponse({"error": "Operations body exceeds 512 KiB"}, status_code=413)
        request._body = bytes(content)
        return await call_next(request)

    async def actor(request):
        value = authenticate(request)
        if inspect.isawaitable(value):
            value = await value
        if not isinstance(value, Principal):
            raise HTTPException(401, "Verified operations identity required")
        return value

    actor.__annotations__["request"] = Request

    @app.exception_handler(PermissionError)
    async def denied(request, error):
        return JSONResponse({"error": str(error)}, status_code=403)

    @app.exception_handler(ValueError)
    async def invalid(request, error):
        return JSONResponse({"error": str(error)}, status_code=409)

    @app.exception_handler(KeyError)
    async def missing(request, error):
        return JSONResponse({"error": "Node/resource unavailable"}, status_code=404)

    @app.get("/operations/evidence/{digest}")
    def probe_evidence(digest: str, identity=Depends(actor)):
        return service.evidence(digest, identity)

    @app.get("/operations/nodes")
    def nodes(after: str = "", limit: int = 100, identity=Depends(actor)):
        identity.require("operations:read")
        if not 1 <= limit <= 100 or len(after) > 128:
            raise ValueError("Invalid node cursor or page size")
        with service.db() as db:
            items = [
                r["node"]
                for r in db.execute(
                    "SELECT node FROM op_nodes WHERE node>? ORDER BY node LIMIT ?",
                    (after, limit + 1),
                )
            ]
        return {
            "items": [service.state(n) for n in items[:limit]],
            "next_cursor": items[limit - 1] if len(items) > limit else None,
        }

    @app.get("/operations/nodes/{node}")
    def state(node: str, identity=Depends(actor)):
        identity.require("operations:read")
        return service.state(node)

    @app.post("/operations/nodes/{node}/heartbeat")
    def heartbeat(node: str, body: dict, identity=Depends(actor)):
        return service.heartbeat(node, body, identity)

    @app.post("/operations/nodes/{node}/challenge")
    def challenge(node: str, body: dict, identity=Depends(actor)):
        return service.challenge(
            node,
            card=body.get("card", ""),
            check=body.get("check", "endpoint_reachable"),
            actor=identity,
        )

    @app.get("/operations/challenges")
    def assigned(identity=Depends(actor)):
        identity.require("operations:report")
        with service.db() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM op_challenges WHERE reviewer=? AND used=0 AND expires>? ORDER BY issued LIMIT 100",
                    (identity.subject, service.clock()),
                )
            ]
        return {"items": rows}

    @app.post("/operations/receipts")
    def receipt(body: dict, identity=Depends(actor)):
        return service.receipt(body, identity)

    @app.post("/operations/nodes/{node}/endorse")
    def endorse(node: str, body: dict, identity=Depends(actor)):
        return service.publish_evidence(node, body["receipt_id"], identity)

    @app.post("/operations/nodes/{node}/cases")
    def quarantine(node: str, body: dict, identity=Depends(actor)):
        return {
            "case": service.open_case(node, body.get("card", ""), body.get("reason", ""), identity)
        }

    @app.post("/operations/cases/{case}/appeal")
    def appeal(case: int, body: dict, identity=Depends(actor)):
        service.appeal(case, body.get("note", ""), identity)
        return {"accepted": True}

    @app.post("/operations/cases/{case}/resolve")
    def resolve(case: int, body: dict, identity=Depends(actor)):
        if type(body.get("restore")) is not bool:
            raise ValueError("Explicit restore boolean required")
        service.resolve_case(
            case, restore=body["restore"], note=body.get("note", ""), actor=identity
        )
        return {"accepted": True}

    @app.post("/operations/receipts/{receipt_id}/adjudicate")
    def adjudicate(receipt_id: str, body: dict, identity=Depends(actor)):
        service.adjudicate(receipt_id, body.get("note", ""), identity)
        return {"accepted": True}

    @app.post("/operations/nodes/{node}/withdraw")
    def withdraw(node: str, body: dict, identity=Depends(actor)):
        service.withdraw(node, body.get("card", ""), body.get("reason", ""), identity)
        return {"accepted": True}

    @app.post("/operations/nodes/{node}/reinstate")
    def reinstate(node: str, body: dict, identity=Depends(actor)):
        service.reinstate(node, body.get("card", ""), body.get("note", ""), identity)
        return {"accepted": True}

    @app.get("/operations/changes")
    def changes(after: int = 0, limit: int = 100, identity=Depends(actor)):
        identity.require("operations:sync")
        return service.changes(after, limit)

    @app.post("/operations/peers/{origin}/consume")
    def consume(origin: str, body: dict, identity=Depends(actor)):
        return service.consume(origin, body, identity)

    @app.post("/operations/nodes/{node}/remediation")
    def remediation(node: str, identity=Depends(actor)):
        if not journal:
            raise ValueError("Remediation journal not configured")
        return {"items": journal.refresh(node, identity)}

    return app
