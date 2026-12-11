"""Shared fixtures: a minimal valid card and an httpx mock transport."""

from __future__ import annotations

import json

import httpx
import pytest

MINIMAL_CARD = {
    "geocard_version": "1.0",
    "id": "demo.lst",
    "type": "data",
    "name": "Land surface temperature",
    "description": "Monthly LST composite used by the kernel tests.",
}

CARD_11 = {
    "geocard_version": "1.1",
    "id": "demo.sst-11",
    "type": "data",
    "name": "Sea surface temperature",
    "description": "GeoCard 1.1 card exercising the ISO 19115 profile modules.",
    "spatial": {
        "bbox": [30, -10, 60, 20],
        "crs": "EPSG:4326",
        "vertical": {"min": 0, "max": 50, "unit": "m", "crs": "EPSG:5703"},
    },
    "bands": [
        {"name": "sst", "semantics": {"standard_name": "sea_surface_temperature", "unit": "K"}}
    ],
    "citation": {"responsible": [{"role": "pointOfContact", "organisation": "NOAA"}]},
    "topic_categories": ["oceans"],
    "extensions": {"x-demo-note": {"reviewed": True}},
}


@pytest.fixture
def minimal_card() -> dict:
    return dict(MINIMAL_CARD)


@pytest.fixture
def card_11() -> dict:
    return json.loads(json.dumps(CARD_11))


def make_client(handler, base_url: str = "http://node.test") -> httpx.Client:
    """An httpx client whose transport answers from ``handler``."""
    return httpx.Client(transport=httpx.MockTransport(handler), base_url=base_url)
