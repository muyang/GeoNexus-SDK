"""Run the language-neutral contract vectors (contracts/conformance/) against the SDK.

The contract files are the single source of truth shared with other
implementations; this runner makes them executable in Python CI, so the SDK
and the contract cannot drift apart unnoticed. Every vector goes through the
real HTTP transport (``GeoMCPServer.create_app``) from a local or a remote
client address, against the fixture the vector names.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from contract_fixtures import FIXTURES
from fastapi.testclient import TestClient

from geonexus.geomcp import CONFORMANCE_CLASSES

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
INDEX = json.loads((CONTRACTS / "conformance" / "index.json").read_text(encoding="utf-8"))
CLIENTS = {"local": ("127.0.0.1", 50000), "remote": ("203.0.113.7", 50000)}


def _cases() -> list[Any]:
    cases = []
    for name, entry in INDEX["classes"].items():
        data = json.loads((CONTRACTS / "conformance" / entry["file"]).read_text(encoding="utf-8"))
        for vector in data["vectors"]:
            fixture = vector.get("fixture", entry["default_fixture"])
            cases.append(pytest.param(name, fixture, vector, id=f"{name}:{vector['id']}"))
    return cases


def _dig(value: Any, path: str) -> Any:
    for part in path.split("."):
        assert isinstance(value, dict) and part in value, f"missing {path!r}"
        value = value[part]
    return value


def _check(expect: dict[str, Any], status: int, body: Any, request: dict | None) -> None:
    if "httpStatus" in expect:
        assert status == expect["httpStatus"], body
    if "status" in expect:
        assert status == expect["status"], body
    for key in expect.get("bodySchema", {}).get("required", []):
        assert key in body
    if "jsonrpc" in expect:
        assert body.get("jsonrpc") == expect["jsonrpc"]
    if "id" in expect:
        assert body.get("id") == expect["id"]
    elif request is not None and "id" in request and body.get("id") is not None:
        assert body["id"] == request["id"]
    if expect.get("hasError"):
        assert "error" in body, body
        error = body["error"]
        if "errorCode" in expect:
            assert error["code"] == expect["errorCode"], error
        if "errorReason" in expect:
            assert (error.get("data") or {}).get("reason") == expect["errorReason"], error
    if expect.get("hasResult"):
        assert "result" in body, body
        result = body["result"]
        schema = expect.get("resultSchema", {})
        for key in schema.get("required", []):
            assert key in result, key
        for key, value in schema.items():
            if key != "required":
                assert result.get(key) == value, (key, result.get(key))
        for key, items in expect.get("resultIncludes", {}).items():
            missing = [i for i in items if i not in result.get(key, [])]
            assert not missing, (key, missing)
        for path, value in expect.get("resultEquals", {}).items():
            assert _dig(result, path) == value, path


@pytest.mark.parametrize("class_name,fixture,vector", _cases())
def test_contract_vector(class_name: str, fixture: str, vector: dict, tmp_path: Path) -> None:
    node = FIXTURES[fixture](tmp_path)
    client = CLIENTS[vector.get("client", "local")]
    headers = vector.get("headers", {})
    with TestClient(node.create_app(), client=client) as http:
        if "httpPath" in vector:
            response = http.request(vector.get("httpMethod", "GET"), vector["httpPath"])
            request = None
        else:
            for step in vector.get("setup", []):
                http.post("/geomcp", json=step, headers=headers)
            request = vector["request"]
            response = http.post("/geomcp", json=request, headers=headers)
    _check(vector["expect"], response.status_code, response.json(), request)


def test_index_covers_every_conformance_class() -> None:
    assert set(INDEX["classes"]) == set(CONFORMANCE_CLASSES)
    for name, entry in INDEX["classes"].items():
        cls = CONFORMANCE_CLASSES[name]
        assert entry["version"] == cls.version and entry["tier"] == cls.tier
        data = json.loads((CONTRACTS / "conformance" / entry["file"]).read_text(encoding="utf-8"))
        assert data["conformance_class"] == cls.id
        assert data["vectors"], f"{name} has no vectors"
    assert set(FIXTURES) == set(INDEX["fixtures"])


def test_every_class_error_code_is_exercised() -> None:
    """Each error code a class owns appears in at least one of its vectors."""
    for name, entry in INDEX["classes"].items():
        data = json.loads((CONTRACTS / "conformance" / entry["file"]).read_text(encoding="utf-8"))
        seen = {v["expect"].get("errorCode") for v in data["vectors"]}
        untested = set(CONFORMANCE_CLASSES[name].error_codes) - seen
        assert not untested, f"{name}: no vector for error code(s) {sorted(untested)}"


def test_contract_version_is_consistent() -> None:
    version = (CONTRACTS / "VERSION").read_text().strip()
    assert INDEX["contract_version"] == version
    for entry in INDEX["classes"].values():
        data = json.loads((CONTRACTS / "conformance" / entry["file"]).read_text(encoding="utf-8"))
        assert data["contract_version"] == version


def test_mocks_match_the_sdk() -> None:
    """contracts/mocks/ are what the Java side develops against: keep them truthful."""
    from geonexus.geomcp import build_manifest, error_code_owner

    caps = json.loads((CONTRACTS / "mocks" / "capabilities.json").read_text(encoding="utf-8"))
    manifest = build_manifest({}, write_auth=False)
    assert {k: caps["result"][k] for k in manifest} == manifest
    for path in sorted((CONTRACTS / "mocks" / "errors").glob("*.json")):
        code = json.loads(path.read_text(encoding="utf-8"))["error"]["code"]
        assert code < 0 or error_code_owner(code) is not None, (path.name, code)
