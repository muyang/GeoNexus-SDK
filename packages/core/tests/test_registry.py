"""Registry client: REST mapping, review vocabulary, error handling."""

from __future__ import annotations

import json

import httpx
import pytest

from geonexus_core.geocard import GeoCard
from geonexus_core.registry import RegistryClient, RegistryClientError
from tests.conftest import make_client


def _card(minimal_card) -> GeoCard:
    return GeoCard.model_validate(minimal_card)


def test_register_posts_the_card_and_node_url(minimal_card):
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "demo.lst", "status": "approved"})

    client = RegistryClient("http://reg.test", client=make_client(handler, "http://reg.test"))
    result = client.register(_card(minimal_card), "http://node.test")

    assert seen["method"] == "POST"
    assert seen["path"] == "/cards"
    assert seen["body"]["node_url"] == "http://node.test"
    assert seen["body"]["card"]["id"] == "demo.lst"
    assert result["status"] == "approved"


def test_register_can_submit_for_review(minimal_card):
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"id": "demo.lst", "status": "pending"})

    client = RegistryClient("http://reg.test", client=make_client(handler, "http://reg.test"))
    client.register(_card(minimal_card), "http://node.test", status="pending")
    assert seen["status"] == "pending"


def test_search_passes_filters_as_query_parameters():
    seen = {}

    def handler(request):
        seen["query"] = dict(request.url.params)
        return httpx.Response(200, json={"cards": []})

    client = RegistryClient("http://reg.test", client=make_client(handler, "http://reg.test"))
    client.search(capability="zonal_statistics", type="data")

    assert seen["query"]["capability"] == "zonal_statistics"
    assert seen["query"]["type"] == "data"


def test_registry_error_carries_status_and_detail():
    def handler(request):
        return httpx.Response(404, json={"detail": "card not found"})

    client = RegistryClient("http://reg.test", client=make_client(handler, "http://reg.test"))
    with pytest.raises(RegistryClientError) as excinfo:
        client.get("missing")
    assert excinfo.value.code == 404
    assert "card not found" in str(excinfo.value)


def test_review_vocabulary_is_exported():
    from geonexus_core.registry.models import REVIEW_STATUSES

    assert REVIEW_STATUSES == ("pending", "approved", "rejected")
