"""Security floor C7 (docs/LAYERING.md): no unauthenticated writes off-loopback.

Bind time: a node refuses to listen beyond loopback without write auth unless
the operator overrides explicitly. Request time: with no credentials, writes
and file egress are accepted from the local machine only — however the app
is served. Discovery stays open; unknown methods still get METHOD_NOT_FOUND.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from geonexus.geomcp import ConformanceClass, GeoMCPExtension, GeoMCPServer
from geonexus.geomcp.security import (
    InsecureBindError,
    is_local_client,
    is_loopback,
    is_write_method,
    require_secure_bind,
)

REMOTE = ("203.0.113.7", 50000)  # TEST-NET-3: a non-loopback peer
LOCAL = ("127.0.0.1", 50000)


def _rpc(method: str, params: dict | None = None) -> dict:
    return {"jsonrpc": "2.0", "id": "1", "method": method, "params": params or {}}


def _server(**kwargs) -> GeoMCPServer:
    server = GeoMCPServer(name="c7", **kwargs)
    server.register_tool("echo", lambda p: {"echo": p})
    return server


# --------------------------------------------------------------------------- #
# Address classification
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "host,expected",
    [
        ("127.0.0.1", True),
        ("127.1.2.3", True),
        ("::1", True),
        ("[::1]", True),
        ("localhost", True),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.1.10", False),
        ("node.example.org", False),  # a hostname may resolve anywhere
        ("", False),
    ],
)
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected


def test_client_classification_and_write_methods() -> None:
    assert is_local_client("127.0.0.1") and is_local_client(None)
    assert is_local_client("testclient")  # in-process transport, not a network peer
    assert not is_local_client("203.0.113.7")
    assert is_write_method("geo.execute") and is_write_method("geo.invoke")
    assert is_write_method("x-vendor.mutate")  # fail safe for extension methods
    assert not is_write_method("geo.describe") and not is_write_method("geo.plan")


# --------------------------------------------------------------------------- #
# Bind time
# --------------------------------------------------------------------------- #
def test_non_loopback_bind_without_auth_is_refused() -> None:
    server = _server()
    with pytest.raises(InsecureBindError, match="--insecure"):
        server.run(host="0.0.0.0", port=0)  # refused before uvicorn starts
    require_secure_bind(server, "127.0.0.1")  # loopback is always fine


def test_credentials_or_explicit_override_allow_remote_bind(caplog) -> None:
    require_secure_bind(_server(api_keys={"k"}), "0.0.0.0")
    insecure = _server()
    with caplog.at_level("WARNING"):
        require_secure_bind(insecure, "0.0.0.0", allow_insecure=True)
    assert "WITHOUT write authentication" in caplog.text
    assert insecure.capabilities()["security"]["remote_writes"] == "open_insecure"


def test_manifest_reports_remote_write_policy() -> None:
    assert _server().capabilities()["security"] == {
        "write_auth": "none",
        "remote_writes": "loopback_only",
    }
    assert _server(api_keys={"k"}).capabilities()["security"] == {
        "write_auth": "required",
        "remote_writes": "authenticated",
    }


def test_geonode_refuses_insecure_thread_bind() -> None:
    from geonexus.geonode import GeoNode

    node = GeoNode(name="n", port=0, enable_plugins=False)
    with pytest.raises(InsecureBindError):
        node.start_in_thread(host="0.0.0.0", port=0)
    GeoNode(name="k", port=0, enable_plugins=False, api_keys={"k"}).check_bind("0.0.0.0")


def test_cli_refuses_insecure_node_start_before_serving(capsys) -> None:
    from geonexus.cli import main

    assert main(["node", "start", "--host", "0.0.0.0", "--port", "0", "--bare"]) == 2
    assert "no write authentication" in capsys.readouterr().err


def test_cli_reads_node_keys_from_flag_and_env(monkeypatch) -> None:
    import argparse

    from geonexus.cli import _node_api_keys

    monkeypatch.setenv("GEONEXUS_NODE_API_KEYS", "e1, e2")
    assert _node_api_keys(argparse.Namespace(api_key=["f1"])) == {"f1", "e1", "e2"}


# --------------------------------------------------------------------------- #
# Request time (however the app is served)
# --------------------------------------------------------------------------- #
def test_remote_write_without_auth_is_refused_but_discovery_stays_open() -> None:
    app = _server().create_app()
    with TestClient(app, client=REMOTE) as remote:
        denied = remote.post("/geomcp", json=_rpc("geo.execute", {"skill": "echo"}))
        assert denied.status_code == 401
        assert denied.json()["error"]["code"] == 2011
        assert denied.json()["error"]["data"]["reason"] == "remote_write_requires_auth"
        assert remote.post("/geomcp", json=_rpc("geo.capabilities")).status_code == 200
        assert remote.get("/health").status_code == 200
        unknown = remote.post("/geomcp", json=_rpc("geo.nope")).json()
        assert unknown["error"]["code"] == -32601  # C3 before any auth decision
        assert remote.get("/artifact", params={"path": "x"}).status_code == 401
    with TestClient(app, client=LOCAL) as local:
        ok = local.post("/geomcp", json=_rpc("geo.execute", {"skill": "echo"}))
        assert ok.status_code == 200 and ok.json()["result"]["status"] == "ok"


def test_remote_write_with_key_or_override() -> None:
    with TestClient(_server(api_keys={"k"}).create_app(), client=REMOTE) as remote:
        body = _rpc("geo.execute", {"skill": "echo"})
        assert remote.post("/geomcp", json=body).status_code == 401
        ok = remote.post("/geomcp", json=body, headers={"X-API-Key": "k"})
        assert ok.status_code == 200
    with TestClient(_server(allow_insecure=True).create_app(), client=REMOTE) as remote:
        assert (
            remote.post("/geomcp", json=_rpc("geo.execute", {"skill": "echo"})).status_code == 200
        )


class _Mutator(GeoMCPExtension):
    name = "x-mutator"

    def conformance_class(self) -> ConformanceClass:
        return ConformanceClass(
            "x-mutator", "0.1", "extension", "experimental", "m", methods=("x-mutator.set",)
        )

    def methods(self):
        return {"x-mutator.set": lambda params: {"set": True}}


def test_extension_methods_are_treated_as_writes() -> None:
    server = _server(api_keys={"k"}, extensions=[_Mutator()])
    with TestClient(server.create_app(), client=LOCAL) as client:
        assert client.post("/geomcp", json=_rpc("x-mutator.set")).status_code == 401
        ok = client.post("/geomcp", json=_rpc("x-mutator.set"), headers={"X-API-Key": "k"})
        assert ok.json()["result"] == {"set": True}


@pytest.mark.asyncio
async def test_mcp_bridge_refuses_remote_writes_without_auth() -> None:
    from geonexus.mcp_adapter import _ExecutionAuthApp

    called, sent = [], []

    async def downstream(scope, receive, send):
        called.append(await receive())

    body = json.dumps({"method": "tools/call", "params": {"name": "geo_execute"}}).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    wrapper = _ExecutionAuthApp(downstream, set(), _server())
    await wrapper(
        {"type": "http", "method": "POST", "headers": [], "client": REMOTE}, receive, send
    )
    assert not called and sent[0]["status"] == 401
    await wrapper({"type": "http", "method": "POST", "headers": [], "client": LOCAL}, receive, send)
    assert called and called[0]["body"] == body
