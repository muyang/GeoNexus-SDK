"""GeoCard 1.1 lifecycle: ISO 19115-aligned model, disclosure tiers, completeness
profile, automatic generation, revision and publication (docs/GEOCARD_ISO19115.md)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from geonexus.geocard import GeoCard
from geonexus.geocard.disclosure import IDENTITY, TIERS, deviations, disclose, tier_of
from geonexus.geocard.enrich import finalize, suggest_topics
from geonexus.geocard.iso19115 import (
    CROSSWALK,
    ISOMetadataError,
    from_iso_xml,
    to_iso19115_xml,
)
from geonexus.geocard.profile import assess
from geonexus.geocard.revision import (
    BREAKING,
    COMPATIBLE,
    EDITORIAL,
    NONE,
    bump_contract_version,
    card_digest,
    classify,
    diff_cards,
    revise,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "geocard.schema.json").read_text())
NOW = "2026-11-24T00:00:00+00:00"


def full_card() -> dict:
    """A complete GeoCard 1.1 data card (every mandatory module present)."""
    return {
        "geocard_version": "1.1",
        "id": "flyway-sites",
        "type": "data",
        "name": "Flyway wetland sites",
        "description": "Priority wetland sites along the East Asian–Australasian Flyway.",
        "tags": ["wetland", "waterbird"],
        "topic_categories": ["inlandWaters", "biota"],
        "spatial": {"bbox": [90.0, -10.0, 150.0, 55.0], "crs": "EPSG:4326", "resolution": 30},
        "temporal": {"start": "2020-01-01T00:00:00Z", "end": "2024-12-31T00:00:00Z"},
        "size": {"features": 120, "bytes": 52000},
        "fields": [
            {"name": "site", "type": "string"},
            {"name": "area_ha", "type": "float", "unit": "ha", "semantics": {"unit": "har"}},
        ],
        "access": {
            "protocol": "geomcp",
            "endpoint": "http://node.example/geomcp",
            "auth": "apikey",
            "format": "GeoJSON",
        },
        "license": "CC-BY-4.0",
        "compliance": {"sensitivity": "public"},
        "metadata": {
            "provider": {
                "role": "pointOfContact",
                "organisation": "Flyway Partnership",
                "email": "data@example.org",
            },
            "created": NOW,
            "locale": {"language": "eng", "country": "AU", "encoding": "utf8"},
            "other_locales": [{"language": "zho"}],
        },
        "i18n": {"zho": {"name": "迁飞路线湿地站点"}},
        "citation": {
            "identifiers": [{"code": "10.5281/zenodo.1", "codespace": "doi"}],
            "edition": "1.0.0",
            "responsible": [
                {"role": "owner", "organisation": "Flyway Partnership", "email": "data@example.org"}
            ],
            "online": [{"url": "https://example.org/flyway", "function": "information"}],
            "references": ["Doe et al. (2024) Flyway site atlas."],
        },
        "constraints": {"access": ["unrestricted"], "quota": {"requests_per_minute": 60}},
        "maintenance": {"frequency": "annually", "notes": ["Updated after each survey."]},
        "distribution": {"formats": [{"name": "GeoJSON"}]},
        "extensions": {"x-flyway": {"partner_code": "EAAF"}},
    }


def operator_card() -> dict:
    return {
        "geocard_version": "1.1",
        "id": "ndvi-op",
        "type": "skill",
        "name": "NDVI",
        "description": "Normalized difference vegetation index.",
        "capabilities": ["ndvi"],
        "inputs": [
            {
                "name": "red",
                "type": "raster",
                "required": True,
                "semantics": {"standard_name": "surface_reflectance_red"},
            },
            {
                "name": "nir",
                "type": "raster",
                "required": True,
                "semantics": {"standard_name": "surface_reflectance_nir"},
            },
        ],
        "outputs": [{"name": "ndvi", "type": "raster", "semantics": {"unit": "1"}}],
        "execution": {"mode": "sync", "timeout_s": 60},
        "access": {"protocol": "geomcp", "endpoint": "http://node.example/geomcp"},
    }


# --------------------------------------------------------------------------- #
# Model & schema
# --------------------------------------------------------------------------- #
def test_full_11_card_is_schema_valid_and_round_trips() -> None:
    card = GeoCard.model_validate(full_card()).validate()
    assert card.to_dict()["metadata"]["locale"]["language"] == "eng"
    assert GeoCard.model_validate(operator_card()).validate()


def test_legacy_cards_serialize_exactly_as_before() -> None:
    legacy = {"geocard_version": "1.0", "id": "x", "type": "data", "name": "n", "description": "d"}
    out = GeoCard.model_validate(legacy).to_dict()
    assert set(out) == {*legacy, "tags", "bands", "inputs", "outputs", "capabilities"}


def test_schema_rejects_bad_codes_and_unnamespaced_extensions() -> None:
    from geonexus.geocard import validate_card_schema

    bad = full_card()
    bad["topic_categories"] = ["wetlands"]
    assert not validate_card_schema(bad).valid
    bad = full_card()
    bad["extensions"] = {"flyway": {}}
    assert not validate_card_schema(bad).valid


# --------------------------------------------------------------------------- #
# Disclosure tiers
# --------------------------------------------------------------------------- #
def test_every_tier_rule_names_a_real_schema_path() -> None:
    props = SCHEMA["properties"]
    for rule in TIERS:
        if rule.path.startswith("x-"):
            continue  # legacy top-level extension block, not a schema property
        head, _, rest = rule.path.partition(".")
        assert head in props, rule.path
        if rest:
            assert rest in props[head].get("properties", {}), rule.path
    # and every top-level property has a tier (identity or a rule)
    covered = {r.path.split(".")[0] for r in TIERS} | set(IDENTITY)
    assert set(props) <= covered | {"params", "composition", "recipe_ref"}


def test_tiers_are_cumulative_and_system_fields_never_leak() -> None:
    card = full_card()
    l1, l2, l3 = (disclose(card, lvl) for lvl in ("L1", "L2", "L3"))
    for view in (l1, l2, l3):
        assert all(k in view for k in IDENTITY)
        assert "maintenance" not in view and "distribution" not in view
        assert "provider" not in view.get("metadata", {})
    assert "spatial" not in l1 and "spatial" in l2
    assert "fields" in l1 and "topic_categories" in l1 and "i18n" in l1
    assert l1["citation"] == {"identifiers": card["citation"]["identifiers"]}
    assert "auth" in l2["access"] and "endpoint" not in l2["access"]
    assert "endpoint" in l3["access"] and "responsible" in l3["citation"]
    assert l3["metadata"] == {
        "locale": card["metadata"]["locale"],
        "other_locales": card["metadata"]["other_locales"],
    }
    owner = disclose(card, "L3", include_system=True)
    assert owner["maintenance"] == card["maintenance"]
    assert GeoCard.model_validate(l1).validate()  # a view is still a valid card


def test_deviations_from_geocard_explained_are_documented() -> None:
    devs = {r.path: r for r in deviations()}
    assert {"citation", "i18n", "constraints"} <= set(devs)
    assert all(r.reason for r in devs.values())
    assert tier_of("access.endpoint") == "L3" and tier_of("access.auth") == "L2"
    assert tier_of("unknown_field") == "L3"


# --------------------------------------------------------------------------- #
# Completeness profile
# --------------------------------------------------------------------------- #
def test_complete_card_is_publishable() -> None:
    report = assess(full_card())
    assert report.publishable and report.discoverable and report.invocable, report.to_dict()
    assert assess(
        {
            **operator_card(),
            **{
                k: full_card()[k]
                for k in ("metadata", "citation", "topic_categories", "license", "i18n")
            },
        }
    ).publishable


def test_profile_separates_discovery_contract_and_publication() -> None:
    card = full_card()
    del card["topic_categories"]
    report = assess(card)
    assert not report.discoverable and report.invocable and not report.publishable
    op = operator_card()
    del op["inputs"]
    report = assess(op)
    assert not report.invocable
    assert any(f.code == "input-contract" and f.tier == "L1" for f in report.findings)


def test_legacy_cards_get_warnings_not_errors() -> None:
    legacy = {
        "geocard_version": "1.0",
        "id": "x",
        "type": "data",
        "name": "n",
        "description": "d",
        "spatial": {"bbox": [0, 0, 1, 1], "crs": "EPSG:4326"},
        "bands": [{"name": "b1"}],
    }
    report = assess(legacy)
    assert not report.strict and report.publishable
    assert {f.severity for f in report.findings} <= {"warning", "info"}
    assert not assess(legacy, strict=True).publishable


def test_findings_flag_what_finalize_can_fill() -> None:
    card = full_card()
    del card["metadata"]
    auto = {f.code for f in assess(card).findings if f.autofix}
    assert {"metadata-provider", "metadata-timestamp", "default-language"} <= auto
    filled, paths, _ = finalize(card, provider="Flyway Partnership", now=NOW)
    assert {"metadata.provider", "metadata.created", "metadata.locale.language"} <= set(paths)
    assert assess(filled).publishable


# --------------------------------------------------------------------------- #
# Enrichment
# --------------------------------------------------------------------------- #
def test_finalize_never_overwrites_and_keeps_suggestions_separate() -> None:
    card = {
        "geocard_version": "1.0",
        "id": "dem",
        "type": "data",
        "name": "SRTM DEM",
        "description": "Elevation model",
        "provenance": {"provider": "NASA"},
    }
    out, filled, suggestions = finalize(card, now=NOW)
    assert out["geocard_version"] == "1.1"
    assert "topic_categories" not in out and suggestions["topic_categories"] == ["elevation"]
    assert out["citation"]["responsible"] == [{"role": "resourceProvider", "organisation": "NASA"}]
    again, filled_again, _ = finalize(out, provider="someone-else", now="2030-01-01")
    assert again["metadata"]["provider"] == out["metadata"]["provider"]
    assert "metadata.created" not in filled_again
    accepted, _, _ = finalize(card, accept_suggestions=True, now=NOW)
    assert accepted["topic_categories"] == ["elevation"]


def test_topic_suggestions_are_keyword_based() -> None:
    assert suggest_topics({"name": "Sentinel-2 NDVI"}) == ["biota", "imageryBaseMapsEarthCover"]
    assert suggest_topics({"name": "zzz"}) == []


# --------------------------------------------------------------------------- #
# Revision
# --------------------------------------------------------------------------- #
def _changed(mutate) -> str:
    old = full_card()
    new = copy.deepcopy(old)
    mutate(new)
    return classify(diff_cards(old, new))


@pytest.mark.parametrize(
    "mutate,expected",
    [
        (lambda c: c.update(description="Better words."), EDITORIAL),
        (lambda c: c["citation"]["references"].append("More."), EDITORIAL),
        (lambda c: c["fields"].append({"name": "obs", "type": "string"}), COMPATIBLE),
        (lambda c: c["spatial"].update(bbox=[80, -20, 160, 60]), COMPATIBLE),
        (lambda c: c["constraints"]["quota"].update(requests_per_minute=120), COMPATIBLE),
        (lambda c: c["fields"].pop(), BREAKING),
        (lambda c: c["fields"][0].update(type="integer"), BREAKING),
        (lambda c: c["spatial"].update(crs="EPSG:3857"), BREAKING),
        (lambda c: c["spatial"].update(bbox=[100, 0, 120, 20]), BREAKING),
        (lambda c: c.update(license="CC-BY-NC-4.0"), BREAKING),
        (lambda c: c["compliance"].update(sensitivity="restricted"), BREAKING),
        (lambda c: c["constraints"]["quota"].update(requests_per_minute=10), BREAKING),
        (lambda c: c["metadata"]["provider"].update(phone="+61"), NONE),
        (lambda c: c["maintenance"].update(frequency="monthly"), NONE),
    ],
)
def test_revision_classification(mutate, expected) -> None:
    assert _changed(mutate) == expected


def test_operator_contract_changes() -> None:
    old = operator_card()
    new = copy.deepcopy(old)
    new["inputs"].append({"name": "mask", "type": "raster"})
    assert classify(diff_cards(old, new)) == COMPATIBLE
    new["inputs"][-1]["required"] = True
    assert classify(diff_cards(old, new)) == BREAKING
    new = copy.deepcopy(old)
    new["execution"]["mode"] = "async"
    assert classify(diff_cards(old, new)) == BREAKING


def test_revise_versions_the_contract_not_the_resource() -> None:
    v1, r1 = revise(None, full_card(), now=NOW)
    assert r1.kind == "initial" and r1.revision == 1 and v1["metadata"]["digest"] == r1.digest
    assert (r1.contract_version, r1.edition) == ("1.0", "1.0.0")
    edited = copy.deepcopy(v1)
    edited["description"] = "Clearer."
    edited, r_ed = revise(v1, edited)
    assert (r_ed.kind, r_ed.contract_version, r_ed.edition) == (EDITORIAL, "1.0", "1.0.0")
    v2 = copy.deepcopy(v1)
    v2["fields"].pop()
    v2, r2 = revise(v1, v2, by="alice", now="2026-12-01T00:00:00Z")
    # breaking → contract MAJOR; the resource edition is the owner's to change
    assert (r2.kind, r2.revision, r2.contract_version, r2.edition) == (BREAKING, 2, "2.0", "1.0.0")
    assert v2["metadata"]["previous_digest"] == r1.digest
    assert v2["metadata"]["created"] == v1["metadata"]["created"]
    v3 = copy.deepcopy(v2)
    v3["fields"].append({"name": "obs", "type": "string"})
    v3, r3 = revise(v2, v3)
    assert (r3.kind, r3.contract_version) == (COMPATIBLE, "2.1")
    same, r4 = revise(v2, copy.deepcopy(v2))
    assert r4.kind == NONE and same["metadata"]["revision"] == 2
    assert bump_contract_version("1.4", EDITORIAL) == "1.4"
    assert bump_contract_version("2026-a", BREAKING) == "2026-a"


def test_digest_ignores_system_fields() -> None:
    a, b = full_card(), full_card()
    b["metadata"]["revised"] = "2030-01-01"
    b["maintenance"]["notes"] = ["x"]
    assert card_digest(a) == card_digest(b)
    b["description"] = "changed"
    assert card_digest(a) != card_digest(b)


# --------------------------------------------------------------------------- #
# ISO 19115
# --------------------------------------------------------------------------- #
def _local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def test_iso_export_structure() -> None:
    xml = to_iso19115_xml(full_card())
    root = ET.fromstring(xml)
    assert _local(root) == "MD_Metadata"
    top = [_local(c) for c in root]
    expected = [
        "metadataIdentifier",
        "defaultLocale",
        "metadataScope",
        "contact",
        "dateInfo",
        "metadataStandard",
        "metadataProfile",
        "otherLocale",
        "referenceSystemInfo",
        "identificationInfo",
        "contentInfo",
        "distributionInfo",
    ]
    assert [t for t in top if t in expected] == expected  # ISO 19115-3 element order
    assert "MD_DataIdentification" in xml and "EX_GeographicBoundingBox" in xml
    assert 'codeListValue="inlandWaters"' not in xml  # topic is an enum, not a codelist
    op = to_iso19115_xml(operator_card())
    assert "SV_ServiceIdentification" in op and op.count("<srv:SV_Parameter>") == 3
    assert op.count("<srv:name>") == 3  # one MemberName per parameter


def test_iso_band_sample_dimension_order() -> None:
    card = full_card()
    card["bands"] = [{"name": "B04", "min": 0, "max": 1, "units": "1", "scale": 0.0001}]
    root = ET.fromstring(to_iso19115_xml(card))
    band = next(e for e in root.iter() if _local(e) == "MD_Band")
    order = [_local(c) for c in band]
    assert order == ["sequenceIdentifier", "maxValue", "minValue", "units", "scaleFactor"]
    assert any(_local(e) == "attributeDescription" for e in root.iter())


def test_iso_round_trip_preserves_iso_mapped_fields() -> None:
    card = full_card()
    back = from_iso_xml(to_iso19115_xml(card))
    for key in (
        "id",
        "name",
        "description",
        "topic_categories",
        "spatial",
        "temporal",
        "license",
        "compliance",
    ):
        assert back[key] == card[key], key
    assert back["maintenance"]["frequency"] == "annually"
    assert back["citation"]["identifiers"][0] == card["citation"]["identifiers"][0]
    assert back["citation"]["responsible"][0]["organisation"] == "Flyway Partnership"
    assert back["metadata"]["locale"] == card["metadata"]["locale"]
    assert GeoCard.model_validate(back).validate()
    op = from_iso_xml(to_iso19115_xml(operator_card()))
    assert op["type"] == "skill"
    assert [i["name"] for i in op["inputs"]] == ["red", "nir"] and op["inputs"][0]["required"]
    assert [o["name"] for o in op["outputs"]] == ["ndvi"]


ISO19139 = """<?xml version="1.0" encoding="UTF-8"?>
<gmd:MD_Metadata xmlns:gmd="http://www.isotc211.org/2005/gmd"
 xmlns:gco="http://www.isotc211.org/2005/gco" xmlns:gml="http://www.opengis.net/gml">
 <gmd:fileIdentifier><gco:CharacterString>csw-123</gco:CharacterString></gmd:fileIdentifier>
 <gmd:language><gmd:LanguageCode codeList="x" codeListValue="eng">eng</gmd:LanguageCode></gmd:language>
 <gmd:hierarchyLevel><gmd:MD_ScopeCode codeList="x" codeListValue="dataset"/></gmd:hierarchyLevel>
 <gmd:contact><gmd:CI_ResponsibleParty>
  <gmd:organisationName><gco:CharacterString>Survey Agency</gco:CharacterString></gmd:organisationName>
  <gmd:contactInfo><gmd:CI_Contact><gmd:address><gmd:CI_Address><gmd:electronicMailAddress>
   <gco:CharacterString>meta@agency.example</gco:CharacterString></gmd:electronicMailAddress>
  </gmd:CI_Address></gmd:address></gmd:CI_Contact></gmd:contactInfo>
  <gmd:role><gmd:CI_RoleCode codeList="x" codeListValue="pointOfContact"/></gmd:role>
 </gmd:CI_ResponsibleParty></gmd:contact>
 <gmd:dateStamp><gco:DateTime>2024-05-01T00:00:00</gco:DateTime></gmd:dateStamp>
 <gmd:referenceSystemInfo><gmd:MD_ReferenceSystem><gmd:referenceSystemIdentifier>
  <gmd:RS_Identifier><gmd:code><gco:CharacterString>4326</gco:CharacterString></gmd:code></gmd:RS_Identifier>
 </gmd:referenceSystemIdentifier></gmd:MD_ReferenceSystem></gmd:referenceSystemInfo>
 <gmd:identificationInfo><gmd:MD_DataIdentification>
  <gmd:citation><gmd:CI_Citation><gmd:title><gco:CharacterString>Land cover 2020</gco:CharacterString></gmd:title>
   <gmd:date><gmd:CI_Date><gmd:date><gco:Date>2021-01-01</gco:Date></gmd:date>
    <gmd:dateType><gmd:CI_DateTypeCode codeList="x" codeListValue="publication"/></gmd:dateType></gmd:CI_Date></gmd:date>
  </gmd:CI_Citation></gmd:citation>
  <gmd:abstract><gco:CharacterString>National land cover map.</gco:CharacterString></gmd:abstract>
  <gmd:resourceMaintenance><gmd:MD_MaintenanceInformation><gmd:maintenanceAndUpdateFrequency>
   <gmd:MD_MaintenanceFrequencyCode codeList="x" codeListValue="annually"/>
  </gmd:maintenanceAndUpdateFrequency></gmd:MD_MaintenanceInformation></gmd:resourceMaintenance>
  <gmd:descriptiveKeywords><gmd:MD_Keywords><gmd:keyword><gco:CharacterString>land cover</gco:CharacterString></gmd:keyword></gmd:MD_Keywords></gmd:descriptiveKeywords>
  <gmd:resourceConstraints><gmd:MD_LegalConstraints><gmd:otherConstraints>
   <gco:CharacterString>CC-BY-4.0</gco:CharacterString></gmd:otherConstraints></gmd:MD_LegalConstraints></gmd:resourceConstraints>
  <gmd:spatialResolution><gmd:MD_Resolution><gmd:distance><gco:Distance uom="m">30</gco:Distance></gmd:distance></gmd:MD_Resolution></gmd:spatialResolution>
  <gmd:topicCategory><gmd:MD_TopicCategoryCode>imageryBaseMapsEarthCover</gmd:MD_TopicCategoryCode></gmd:topicCategory>
  <gmd:extent><gmd:EX_Extent><gmd:geographicElement><gmd:EX_GeographicBoundingBox>
   <gmd:westBoundLongitude><gco:Decimal>73.5</gco:Decimal></gmd:westBoundLongitude>
   <gmd:eastBoundLongitude><gco:Decimal>135.1</gco:Decimal></gmd:eastBoundLongitude>
   <gmd:southBoundLatitude><gco:Decimal>18.1</gco:Decimal></gmd:southBoundLatitude>
   <gmd:northBoundLatitude><gco:Decimal>53.6</gco:Decimal></gmd:northBoundLatitude>
  </gmd:EX_GeographicBoundingBox></gmd:geographicElement></gmd:EX_Extent></gmd:extent>
 </gmd:MD_DataIdentification></gmd:identificationInfo>
</gmd:MD_Metadata>"""


def test_import_iso19139_catalogue_record() -> None:
    card = from_iso_xml(ISO19139)
    assert card["id"] == "csw-123" and card["name"] == "Land cover 2020"
    assert card["spatial"] == {
        "bbox": [73.5, 18.1, 135.1, 53.6],
        "crs": "EPSG:4326",
        "resolution": 30.0,
    }
    assert card["topic_categories"] == ["imageryBaseMapsEarthCover"]
    assert card["license"] == "CC-BY-4.0" and card["maintenance"] == {"frequency": "annually"}
    assert card["metadata"]["provider"] == {
        "role": "pointOfContact",
        "organisation": "Survey Agency",
        "email": "meta@agency.example",
    }
    assert card["metadata"]["locale"]["language"] == "eng"
    assert card["citation"]["dates"] == [{"type": "publication", "date": "2021-01-01"}]
    finalized, _, _ = finalize(card, now=NOW)
    assert GeoCard.model_validate(finalized).validate()


@pytest.mark.parametrize(
    "xml",
    [
        '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><MD_Metadata>&a;</MD_Metadata>',
        "<notmetadata/>",
        "<broken",
    ],
)
def test_iso_import_rejects_unsafe_or_foreign_xml(xml: str) -> None:
    with pytest.raises(ISOMetadataError):
        from_iso_xml(xml)


def test_crosswalk_paths_exist_in_the_schema() -> None:
    props = SCHEMA["properties"]
    for path, iso, module in CROSSWALK:
        head = path.split(".")[0].split("[")[0].split(" ")[0].strip()
        assert head in props, (path, iso)
        assert iso and module


# --------------------------------------------------------------------------- #
# Generation (profile tier)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def geojson(tmp_path: Path) -> Path:
    path = tmp_path / "sites.geojson"
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [100.5, 13.7]},
                        "properties": {
                            "site": "A",
                            "area_ha": 12.5,
                            "surveyed": "2024-03-01",
                            "count": 120,
                        },
                    },
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [106.7, 10.8]},
                        "properties": {
                            "site": "B",
                            "area_ha": 75000,
                            "surveyed": "2024-04-11",
                            "count": None,
                        },
                    },
                ],
            }
        )
    )
    return path


def test_generate_from_geojson_observes_but_never_invents(geojson: Path) -> None:
    from geonexus.register.generate import generate

    result = generate(geojson, now=NOW)
    card = result.card
    assert card["geocard_version"] == "1.1" and card["size"] == {"features": 2}
    assert {f["name"]: f["type"] for f in card["fields"]} == {
        "site": "string",
        "area_ha": "float",
        "surveyed": "date",
        "count": "integer",
        "geometry": "geometry",
    }
    assert card["spatial"]["bbox"] == [100.5, 10.8, 106.7, 13.7]
    assert "provider" not in card.get("provenance", {})  # no tool name as provider
    assert "responsible" not in card.get("citation", {})  # nobody to credit was observed
    assert "topic_categories" not in card and "description" in result.filled
    assert card["description"].startswith("Vector dataset (GeoJSON): 2 feature(s)")
    assert not result.report.publishable
    assert {"metadata.created", "fields", "size.features"} <= set(result.filled)


def test_generate_from_csv_and_overrides(tmp_path: Path) -> None:
    from geonexus.register.generate import generate

    path = tmp_path / "obs.csv"
    path.write_text("lat,lon,species,count\n13.7,100.5,Egret,3\n10.8,106.7,Heron,\n")
    result = generate(
        path,
        overrides={"name": "Bird counts", "license": "CC0-1.0"},
        provider={"organisation": "Survey", "email": "s@example.org"},
        accept_suggestions=True,
        now=NOW,
    )
    card = result.card
    assert card["name"] == "Bird counts" and card["license"] == "CC0-1.0"
    assert {f["name"]: f["type"] for f in card["fields"]}["count"] == "integer"
    assert card["metadata"]["provider"]["email"] == "s@example.org"
    assert "name" not in result.filled and "license" not in result.filled


def test_generate_from_raster_converts_degree_resolution() -> None:
    pytest.importorskip("rasterio")
    from geonexus.register.generate import generate

    result = generate(
        ROOT / "examples/case_studies/legacy/amazon_ndvi/output/ndvi_2015.tif", now=NOW
    )
    card = result.card
    assert card["size"]["width"] == 720 and card["bands"][0]["dtype"] == "float32"
    assert 4000 < card["spatial"]["resolution"] < 5000  # metres, not 0.04 degrees
    assert any("converted from degrees" in w for w in result.warnings)


def test_generate_from_iso_record(tmp_path: Path) -> None:
    from geonexus.register.generate import generate

    path = tmp_path / "record.xml"
    path.write_text(ISO19139)
    result = generate(path, now=NOW)
    assert result.source_kind == "iso" and result.card["name"] == "Land cover 2020"
    assert result.report.discoverable and result.report.invocable


# --------------------------------------------------------------------------- #
# Publication & revision at the registry
# --------------------------------------------------------------------------- #
@pytest.fixture()
def registry():
    from fastapi.testclient import TestClient

    from geonexus.registry import RegistryServer

    server = RegistryServer(name="lifecycle")
    with TestClient(server.create_app()) as http:
        yield server, http


def _put(http, card: dict, **extra):
    return http.put(f"/cards/{card['id']}", json={"card": card, **extra})


def test_registry_applies_safe_revisions_and_holds_breaking_ones(registry) -> None:
    server, http = registry
    card = full_card()
    assert http.post("/cards", json={"card": card, "node_url": "http://node"}).status_code == 201
    assert _put(http, card).json()["status"] == "unchanged"

    edited = copy.deepcopy(card)
    edited["description"] = "Clearer abstract."
    out = _put(http, edited).json()
    assert (out["status"], out["kind"]) == ("revised", EDITORIAL)
    assert http.get(f"/cards/{card['id']}").json()["status"] == "approved"

    broken = copy.deepcopy(edited)
    broken["fields"].pop()
    out = _put(http, broken).json()
    assert (out["status"], out["kind"]) == ("pending-review", BREAKING)
    served = http.get(f"/cards/{card['id']}").json()
    assert len(served["card"]["fields"]) == 2  # callers still see the approved contract
    assert served["pending_revision"]["record"]["kind"] == BREAKING

    assert (
        http.post(f"/cards/{card['id']}/revision/approve", json={"note": "ok"}).status_code == 200
    )
    promoted = http.get(f"/cards/{card['id']}").json()
    assert len(promoted["card"]["fields"]) == 1 and "pending_revision" not in promoted
    history = http.get(f"/cards/{card['id']}/revisions").json()["revisions"]
    assert [r["kind"] for r in history] == ["initial", EDITORIAL, BREAKING]
    assert [r["revision"] for r in history] == [1, 2, 3]
    assert history[-1]["previous_digest"] == history[-2]["digest"]


def test_rejected_revision_keeps_the_approved_card(registry) -> None:
    _, http = registry
    card = full_card()
    http.post("/cards", json={"card": card, "node_url": "http://node"})
    worse = copy.deepcopy(card)
    worse["license"] = "proprietary"
    assert _put(http, worse).json()["status"] == "pending-review"
    assert http.post(f"/cards/{card['id']}/revision/reject").status_code == 200
    entry = http.get(f"/cards/{card['id']}").json()
    assert entry["card"]["license"] == "CC-BY-4.0" and "pending_revision" not in entry
    assert http.post(f"/cards/{card['id']}/revision/reject").status_code == 409


def test_revise_validates_identity_and_schema(registry) -> None:
    _, http = registry
    card = full_card()
    http.post("/cards", json={"card": card, "node_url": "http://node"})
    other = {**card, "id": "someone-else"}
    assert http.put(f"/cards/{card['id']}", json={"card": other}).status_code == 422
    assert _put(http, {**card, "topic_categories": ["nope"]}).status_code == 422
    assert http.put("/cards/missing", json={"card": {**card, "id": "missing"}}).status_code == 404


def test_public_registry_holds_every_change(registry) -> None:
    from fastapi.testclient import TestClient

    from geonexus.registry import RegistryServer

    server = RegistryServer(
        name="public",
        public_submissions=True,
        api_key_principals={
            "k": {"subject": "s", "scopes": ["registry:submit", "registry:review"]}
        },
    )
    with TestClient(server.create_app()) as http:
        card = full_card()
        headers = {"X-API-Key": "k"}
        http.post("/cards", json={"card": card, "node_url": "http://n"}, headers=headers)
        http.post(f"/cards/{card['id']}/approve", headers=headers)
        edited = {**card, "description": "x"}
        out = http.put(f"/cards/{card['id']}", json={"card": edited}, headers=headers).json()
        assert out["status"] == "pending-review"


def test_node_advertise_publishes_revisions(tmp_path) -> None:
    """A changed card used to be silently skipped on 409; now it becomes a revision."""
    import threading
    import time

    import uvicorn

    from geonexus.geonode import GeoNode
    from geonexus.registry import RegistryClient, RegistryServer

    server = RegistryServer(name="adv")
    config = uvicorn.Config(server.create_app(), host="127.0.0.1", port=0, log_level="warning")
    uv = uvicorn.Server(config)
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    while not uv.started:
        time.sleep(0.02)
    port = uv.servers[0].sockets[0].getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    try:
        card = full_card()
        node = GeoNode(name="n", port=0, workdir=tmp_path, enable_plugins=False)
        node.register_geocard(GeoCard.model_validate(card))
        node.advertise(url, endpoint="http://n")
        node.advertise(url, endpoint="http://n")  # unchanged: no new revision
        card["description"] = "Revised abstract."
        restarted = GeoNode(name="n", port=0, workdir=tmp_path, enable_plugins=False)
        restarted.register_geocard(GeoCard.model_validate(card))
        restarted.advertise(url, endpoint="http://n")
        with RegistryClient(url) as client:
            assert client.get(card["id"])["card"]["description"] == "Revised abstract."
            kinds = [r["kind"] for r in client.revisions(card["id"])["revisions"]]
        assert kinds == ["initial", EDITORIAL]
    finally:
        uv.should_exit = True
        thread.join(timeout=5)


# --------------------------------------------------------------------------- #
# Protocol & CLI
# --------------------------------------------------------------------------- #
def test_geo_describe_honours_disclosure_tiers() -> None:
    from geonexus.geomcp import GeoMCPServer, build_request

    server = GeoMCPServer(name="t")
    server.register_geocard(GeoCard.model_validate(full_card()))

    def describe(params):
        return server._dispatcher.dispatch(build_request("geo.describe", params, id=1))

    default = describe({})["result"]["geocards"][0]
    assert "maintenance" not in default and "provider" not in default.get("metadata", {})
    l1 = describe({"disclosure": "L1"})["result"]["geocards"][0]
    assert "spatial" not in l1 and "fields" in l1
    assert describe({"disclosure": "L9"})["error"]["code"] == -32602


def test_cli_lifecycle(tmp_path: Path, geojson: Path, capsys) -> None:
    from geonexus.cli import main

    card = tmp_path / "card.yaml"
    assert (
        main(
            [
                "card",
                "generate",
                str(geojson),
                "-o",
                str(card),
                "--accept-suggestions",
                "--tag",
                "wetland",
                "--provider",
                "Survey",
                "--email",
                "s@example.org",
            ]
        )
        == 0
    )
    assert main(["card", "assess", str(card), "--json"]) == 1  # no responsible party yet
    report = json.loads(capsys.readouterr().out)
    assert report["discoverable"] and not report["publishable"]
    xml = tmp_path / "card.xml"
    assert main(["card", "export-iso", str(card), "-o", str(xml)]) == 0
    assert "MD_Metadata" in xml.read_text()
    edited = tmp_path / "edited.yaml"
    data = GeoCard.load(str(card)).to_dict()
    data["fields"] = data["fields"][:-1]
    GeoCard.model_validate(data).save(str(edited))
    capsys.readouterr()
    assert main(["card", "diff", str(card), str(edited), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == BREAKING
    nxt = tmp_path / "next.yaml"
    assert main(["card", "revise", str(card), str(edited), "-o", str(nxt)]) == 0
    assert GeoCard.load(str(nxt)).to_dict()["metadata"]["revision"] >= 1


# --------------------------------------------------------------------------- #
# Reconciliation with the legacy x-geonexus extension block
# --------------------------------------------------------------------------- #
def legacy_operator() -> dict:
    return {
        "geocard_version": "1.0",
        "id": "legacy-op",
        "type": "skill",
        "name": "Op",
        "description": "Legacy registration-profile operator.",
        "x-geonexus": {
            "revision": "2024.06",
            "input_schema": {"type": "object", "properties": {"x": {"type": "number"}}},
            "output_schema": {"type": "object"},
            "capacity_observation": {"cpu_cores": 8},
            "content_digest": "sha256:" + "a" * 64,
        },
    }


def test_legacy_extension_contract_keys_keep_their_tiers() -> None:
    card = legacy_operator()
    l1 = disclose(card, "L1")
    assert set(l1["x-geonexus"]) == {"input_schema", "output_schema"}
    assert "content_digest" in disclose(card, "L2")["x-geonexus"]
    l3 = disclose(card, "L3")
    assert "revision" in l3["x-geonexus"] and "capacity_observation" not in l3["x-geonexus"]


def test_legacy_extension_changes_are_classified() -> None:
    old = legacy_operator()
    new = copy.deepcopy(old)
    new["x-geonexus"]["input_schema"]["required"] = ["x"]
    assert classify(diff_cards(old, new)) == BREAKING
    new = copy.deepcopy(old)
    new["x-geonexus"]["content_digest"] = "sha256:" + "b" * 64
    assert classify(diff_cards(old, new)) == COMPATIBLE
    new = copy.deepcopy(old)
    new["x-geonexus"]["capacity_observation"] = {"cpu_cores": 4}
    assert classify(diff_cards(old, new)) == NONE


def test_finalize_maps_legacy_keys_onto_iso_modules() -> None:
    card = legacy_operator()
    card["x-geonexus"]["columns"] = [{"name": "a", "type": "integer"}, "b"]
    out, filled, _ = finalize(card, now=NOW)
    assert out["citation"]["edition"] == "2024.06"
    assert out["fields"] == [{"name": "a", "type": "integer"}, {"name": "b"}]
    assert {"citation.edition", "fields"} <= set(filled)


def test_registration_profile_accepts_11_equivalents() -> None:
    from geonexus.registration import validate_profile

    errors = validate_profile(full_card()).profile_errors
    assert not [e for e in errors if "revision" in e or "provider" in e], errors


def test_design_doc_covers_every_crosswalk_row_and_tier_rule() -> None:
    doc = (ROOT / "docs" / "GEOCARD_ISO19115.md").read_text(encoding="utf-8")
    missing = [p for p, _, _ in CROSSWALK if f"`{p}`" not in doc]
    missing += [r.path for r in TIERS if f"`{r.path}`" not in doc]
    assert not missing, f"regenerate the tables in docs/GEOCARD_ISO19115.md: {missing}"
