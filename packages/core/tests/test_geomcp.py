"""GeoMCP: envelope, error codes, client transport."""

from __future__ import annotations

import json

import pytest

from geonexus_core.geomcp import GeoMCPClient, build_request, parse_request
from geonexus_core.geomcp.client import GeoMCPClientError
from geonexus_core.geomcp.protocol import (
    AUTHORIZATION_REQUIRED,
    CONTRACT_NOT_SATISFIED,
    IDEMPOTENCY_CONFLICT,
    INVALID_PARAMS,
    INVOCATION_PENDING,
    METHODS,
    QUOTA_EXCEEDED,
    SKILL_NOT_FOUND,
)
from tests.conftest import make_client


def test_build_request_has_the_jsonrpc_envelope():
    request = build_request("geo.health", {}, id="req-1")
    assert request["jsonrpc"] == "2.0"
    assert request["id"] == "req-1"
    assert request["method"] == "geo.health"
    assert request["params"] == {}


def test_parse_request_round_trips():
    request = build_request("geo.capabilities", {"x": 1}, id="req-2")
    parsed = parse_request(request)
    assert parsed.method == "geo.capabilities"


def test_methods_include_invoke():
    assert "geo.invoke" in METHODS


def test_error_code_ranges_are_disjoint():
    """JSON-RPC reserves negatives; application codes are 2xxx."""
    negative = {INVALID_PARAMS}
    application = {
        CONTRACT_NOT_SATISFIED,
        SKILL_NOT_FOUND,
        QUOTA_EXCEEDED,
        AUTHORIZATION_REQUIRED,
        IDEMPOTENCY_CONFLICT,
        INVOCATION_PENDING,
    }
    assert all(code < 0 for code in negative)
    assert all(2000 <= code < 3000 for code in application)
    assert negative.isdisjoint(application)


def test_manifest_digest_header_is_sent():
    seen = {}

    def handler(request):
        seen["digest"] = request.headers.get("x-geonexus-manifest-digest")
        return _ok(request)

    client = GeoMCPClient(
        "http://node.test",
        client=make_client(handler),
        expected_manifest_digest="sha256:abc123",
    )
    assert client.health() == {}
    assert seen["digest"] == "sha256:abc123"


def test_application_error_carries_its_code():
    """Application failures surface as client errors that keep the code."""

    def handler(request):
        body = json.loads(request.content)
        return _jsonrpc_error(body["id"], SKILL_NOT_FOUND, "no such skill")

    client = GeoMCPClient("http://node.test", client=make_client(handler))
    with pytest.raises(GeoMCPClientError) as excinfo:
        client.execute(skill="missing")
    assert excinfo.value.code == SKILL_NOT_FOUND


def test_transport_failure_is_wrapped():
    import httpx

    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    client = GeoMCPClient("http://node.test", client=make_client(handler))
    with pytest.raises(GeoMCPClientError):
        client.health()


def _ok(request) -> "object":
    import httpx

    body = json.loads(request.content)
    return httpx.Response(
        200,
        json={"jsonrpc": "2.0", "id": body["id"], "result": {}},
    )


def _jsonrpc_error(request_id, code, message):
    import httpx

    return httpx.Response(
        200,
        json={
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        },
    )