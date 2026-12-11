"""GeoCard: schema validation, builder, loader, and the 1.1 modules."""

from __future__ import annotations

import json

import pytest
import yaml

from geonexus_core.geocard import (
    GeoCardBuilder,
    GeoCardValidationError,
    load_geocard,
    load_geocard_dict,
    validate_card_schema,
)


def test_minimal_card_is_valid(minimal_card):
    report = validate_card_schema(minimal_card)
    assert report.valid, report.errors
    assert bool(report) is True


def test_missing_required_fields_are_reported(minimal_card):
    del minimal_card["description"]
    report = validate_card_schema(minimal_card)
    assert not report.valid
    assert any("description" in error for error in report.errors)


def test_unknown_type_is_rejected(minimal_card):
    minimal_card["type"] = "spaceship"
    report = validate_card_schema(minimal_card)
    assert not report.valid
    assert any("type" in error for error in report.errors)


def test_id_pattern_is_enforced(minimal_card):
    minimal_card["id"] = "demo:lst"  # ':' is not allowed
    report = validate_card_schema(minimal_card)
    assert not report.valid
    assert any("id" in error for error in report.errors)


def test_geocard_11_card_is_valid(card_11):
    report = validate_card_schema(card_11)
    assert report.valid, report.errors


def test_geocard_11_rejects_unknown_version(card_11):
    card_11["geocard_version"] = "9.9"
    assert not validate_card_schema(card_11).valid


def test_geocard_11_rejects_extension_keys_without_prefix(card_11):
    card_11["extensions"] = {"demo note": {}}
    report = validate_card_schema(card_11)
    assert not report.valid


def test_geocard_11_rejects_bad_semantics_type(card_11):
    card_11["bands"] = [{"name": "sst", "semantics": {"unit": 42}}]
    report = validate_card_schema(card_11)
    assert not report.valid
    assert any("semantics" in error or "unit" in error for error in report.errors)


def test_builder_produces_a_valid_card():
    card = (
        GeoCardBuilder("demo.built", "data", "Built card", "Assembled through the builder.")
        .tag("demo", "test")
        .spatial(bbox=[0, 0, 1, 1], crs="EPSG:4326")
        .capability("zonal_statistics", "Sum raster values inside polygons")
        .build()
    )
    report = validate_card_schema(card.to_dict())
    assert report.valid, report.errors


def test_builder_defaults_to_geocard_10():
    card = GeoCardBuilder("demo.v", "data", "n", "d").build()
    assert card.geocard_version == "1.0"


def test_loader_reads_json_and_yaml(tmp_path, minimal_card):
    json_path = tmp_path / "card.json"
    json_path.write_text(json.dumps(minimal_card))
    assert load_geocard(json_path).id == "demo.lst"

    yaml_path = tmp_path / "card.yaml"
    yaml_path.write_text(yaml.safe_dump(minimal_card))
    raw = load_geocard_dict(yaml_path)
    assert raw["id"] == "demo.lst"


def test_loader_rejects_invalid_card(tmp_path, minimal_card):
    minimal_card["type"] = "spaceship"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(minimal_card))
    with pytest.raises(GeoCardValidationError):
        load_geocard(path)


def test_card_round_trips_through_model_dump(minimal_card):
    card = load_geocard_dict  # alias kept for the assertion below
    from geonexus_core.geocard import GeoCard

    model = GeoCard.model_validate(minimal_card)
    dumped = model.to_dict()
    assert dumped["id"] == minimal_card["id"]
    assert validate_card_schema(dumped).valid
    assert card is not None
