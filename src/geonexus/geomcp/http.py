"""GeoMCP HTTP transport binding (FastAPI).

This is a **transport binding**, not part of the transport-independent GeoMCP
core: the protocol semantics live in :mod:`geonexus.geomcp.protocol` and
:class:`geonexus.geomcp.server.GeoMCPServer`. Importing this module requires
the ``server`` extra (``pip install 'geonexus-sdk[server]'``); importing the
core does not. See ``docs/LAYERING.md``.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from geonexus_core.geomcp.protocol import (
    AUTHORIZATION_REQUIRED,
    INVALID_PARAMS,
    QUOTA_EXCEEDED,
    GeoMCPProtocolError,
)

from .security import (
    client_host,
    is_write_method,
    remote_write_allowed,
    write_auth_configured,
)
from .server import PROTOCOL_VERSION, _json_safe

if TYPE_CHECKING:
    from .server import GeoMCPServer


def create_app(server: GeoMCPServer) -> FastAPI:
    """Create a FastAPI application exposing the GeoMCP HTTP transport.

    Endpoints:
      - ``POST /geomcp``        — JSON-RPC dispatch
      - ``GET  /health``        — health check
      - ``GET  /capabilities``  — protocol surface

    When :attr:`api_keys` is non-empty, write methods (``geo.execute``,
    ``geo.invoke``) require an ``X-API-Key`` header; discovery methods
    stay open.
    """
    app = FastAPI(title=f"GeoMCP server: {server.name}", version=PROTOCOL_VERSION)

    # CORS：默认**不开**。浏览器客户端（client/ SPA）直连跨域节点时，
    # 运维显式设 GEONODE_CORS_ORIGINS="http://localhost:5175,..." 才放行 ——
    # 无鉴权节点默认对全网浏览器开放执行是事故，不是便利。
    cors_env = os.environ.get("GEONODE_CORS_ORIGINS", "").strip()
    if cors_env:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o.strip() for o in cors_env.split(",") if o.strip()],
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "X-API-Key", "Authorization"],
        )

    from starlette.concurrency import run_in_threadpool

    from ..operations.identity import invocation, resolve_key

    def authenticated(request):
        return resolve_key(
            request.headers.get("X-API-Key"), server.api_key_principals, server.api_keys
        )

    def dispatch_authenticated(request, payload):
        if not isinstance(payload, dict):
            return server._dispatcher.dispatch(payload)
        method = payload.get("method")
        # Unknown methods get METHOD_NOT_FOUND (C3) before any auth decision.
        if not is_write_method(method) or method not in server._dispatcher.methods():
            return server._dispatcher.dispatch(payload)
        if not write_auth_configured(server):
            # C7: with no credentials, writes are local-only unless explicitly overridden.
            if not remote_write_allowed(server, client_host(request)):
                raise GeoMCPProtocolError(
                    AUTHORIZATION_REQUIRED,
                    "This node has no write authentication; writes are accepted from "
                    "the local machine only",
                    {"reason": "remote_write_requires_auth"},
                )
            return server._dispatcher.dispatch(payload)
        if server.api_keys or server.governance:
            try:
                context = authenticated(request)
            except GeoMCPProtocolError:
                if server.governance is None and not server.api_key_principals:
                    raise GeoMCPProtocolError(
                        INVALID_PARAMS, "A valid X-API-Key header is required"
                    ) from None
                raise
            context.require("geo:execute")
            with invocation(context):
                return server._dispatcher.dispatch(payload)
        return server._dispatcher.dispatch(payload)

    @app.get("/operations/quota")
    def quota_status(request: Request):
        if server.governance is None:
            return JSONResponse({"error": "Node-local governance not configured"}, status_code=503)
        try:
            context = authenticated(request)
            from dataclasses import asdict

            return {
                **server.governance.ledger.summary(context),
                "limits": asdict(server.governance.limits(context)),
            }
        except GeoMCPProtocolError:
            return JSONResponse({"error": "Node identity required"}, status_code=403)

    @app.get("/operations/results/{request_id}")
    def invocation_result(request_id: str, request: Request):
        if server.governance is None:
            return JSONResponse({"error": "Node-local governance not configured"}, status_code=503)
        try:
            context = authenticated(request)
            return server.governance.ledger.result(context, request_id)
        except (GeoMCPProtocolError, PermissionError):
            return JSONResponse({"error": "Result unavailable"}, status_code=403)

    @app.get("/operations/results/{request_id}/files/{relative:path}")
    def invocation_file(request_id: str, relative: str, request: Request):
        import hashlib

        from fastapi.responses import FileResponse

        from ..operations.identity import safe_child

        if server.governance is None:
            return JSONResponse({"error": "Node-local governance not configured"}, status_code=503)
        try:
            context = authenticated(request)
            record = server.governance.ledger.result(context, request_id)
            if record["status"] != "completed":
                raise PermissionError("Result not completed")
            base = safe_child(server.governance.root, context.namespace)
            base = safe_child(base, hashlib.sha256(request_id.encode()).hexdigest())
            path = safe_child(base, relative)
            if not path.is_file():
                raise PermissionError("Result unavailable")
            return FileResponse(
                path,
                headers={
                    "Cache-Control": "private, no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        except (GeoMCPProtocolError, PermissionError, ValueError):
            return JSONResponse({"error": "Result unavailable"}, status_code=403)

    @app.post("/geomcp")
    async def geomcp_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {
                        "code": -32700,
                        "message": "Parse error: body must be valid JSON",
                    },
                },
                status_code=400,
            )
        if not isinstance(payload, dict):
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "GeoMCP expects one JSON-RPC object"},
                },
                status_code=400,
            )
        try:
            response = await run_in_threadpool(dispatch_authenticated, request, payload)
        except GeoMCPProtocolError as exc:
            return JSONResponse(
                {"jsonrpc": "2.0", "id": payload.get("id"), "error": exc.to_error()},
                status_code=(403 if exc.data and "scope" in exc.data else 401)
                if exc.code == 2011
                else 429
                if exc.code == 2010
                else 401
                if exc.code == INVALID_PARAMS
                else 400,
            )
        status = 200
        error = response.get("error")
        if isinstance(error, dict):
            code = error.get("code")
            if code in (-32700, -32600):
                status = 400
            elif code in (AUTHORIZATION_REQUIRED, QUOTA_EXCEEDED):
                # Same HTTP semantics whether the error was raised by the auth
                # layer or returned by a governed call: 401/403 and 429.
                data = error.get("data") or {}
                status = (
                    429
                    if code == QUOTA_EXCEEDED
                    else 403
                    if isinstance(data, dict) and "scope" in data
                    else 401
                )
        return JSONResponse(_json_safe(response), status_code=status)

    @app.get("/artifact")
    async def artifact_endpoint(request: Request, path: str):
        """受控读取节点本地产物 —— 只开放白名单根之下的普通文件。

        为什么需要：执行面把产物写在自己机器上（"数据留在原地"），平台要展示
        远端节点跑出来的报告/CSV，就必须有个受控出口，否则永远 404。
        白名单 = 构造参数（GeoNode 传 workdir）+ GEONODE_ARTIFACT_ROOTS + 进程 CWD；
        配置了 api_keys 的节点，取产物同样要带 X-API-Key —— 结果文件可能含敏感内容。
        """
        if server.governance is not None:
            return JSONResponse(
                {"error": "Use tenant-scoped operations/results; arbitrary paths are disabled"},
                status_code=403,
            )
        import mimetypes
        import os as _os

        from fastapi.responses import FileResponse as _FileResponse

        if server.api_keys and request.headers.get("X-API-Key") not in server.api_keys:
            return JSONResponse(
                {"error": "artifact requires a valid X-API-Key header"}, status_code=401
            )
        if not write_auth_configured(server) and not remote_write_allowed(
            server, client_host(request)
        ):
            # C7: file egress is as sensitive as execution.
            return JSONResponse(
                {"error": "artifact requires authentication for remote clients"},
                status_code=401,
            )
        roots = list(server.artifact_roots)
        roots += [r for r in _os.environ.get("GEONODE_ARTIFACT_ROOTS", "").split(_os.pathsep) if r]
        roots.append(_os.getcwd())
        target = _os.path.realpath(_os.path.abspath(path))
        allowed = any(
            target == r or target.startswith(r + _os.sep)
            for r in (_os.path.realpath(x) for x in roots)
        )
        if not allowed:
            return JSONResponse(
                {"error": "artifact path is outside the node's allowed roots"}, status_code=403
            )
        if not _os.path.isfile(target):
            return JSONResponse({"error": "artifact not found"}, status_code=404)
        media = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if media.startswith("text/"):
            media += "; charset=utf-8"
        return _FileResponse(target, media_type=media, filename=_os.path.basename(target))

    @app.get("/health")
    async def health_endpoint() -> dict[str, Any]:
        return server.health()

    @app.get("/capabilities")
    async def capabilities_endpoint() -> dict[str, Any]:
        return server.capabilities()

    return app
