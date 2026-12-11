"""ISO 19115 crosswalk for GeoCard 1.1.

- :data:`CROSSWALK` — the field-by-field mapping (GeoCard path → ISO 19115-1
  element), also rendered in ``docs/GEOCARD_ISO19115.md``.
- :func:`to_iso19115_xml` — export a card as ISO 19115-3 XML (``mdb:MD_Metadata``);
  data uses ``mri:MD_DataIdentification``, operators ``srv:SV_ServiceIdentification``
  (ISO 19119) with their inputs/outputs as ``srv:SV_Parameter``.
- :func:`from_iso_xml` — import ISO 19115-3 **or** ISO 19139 (``gmd``) records,
  the encoding most CSW catalogues (e.g. GeoNetwork) still serve, into a draft card.

The export is a profile, not the full standard: elements GeoCard has no field
for are not invented, and GeoCard-only fields (``fields``, ``execution``,
``extensions`` ...) travel in an ``mdb:metadataExtensionInfo``-free way — they
round-trip through the card, not through ISO. Standard library only; untrusted
XML is size-limited and DTD/entity declarations are refused.
"""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree as ET

from geonexus_core.geocard.codelists import DATA_TYPES, OPERATOR_TYPES, TOPIC_CATEGORIES, TYPE_SCOPE


NS = {
    "mdb": "http://standards.iso.org/iso/19115/-3/mdb/2.0",
    "cit": "http://standards.iso.org/iso/19115/-3/cit/2.0",
    "mri": "http://standards.iso.org/iso/19115/-3/mri/1.0",
    "srv": "http://standards.iso.org/iso/19115/-3/srv/2.1",
    "gex": "http://standards.iso.org/iso/19115/-3/gex/1.0",
    "gco": "http://standards.iso.org/iso/19115/-3/gco/1.0",
    "lan": "http://standards.iso.org/iso/19115/-3/lan/1.0",
    "mcc": "http://standards.iso.org/iso/19115/-3/mcc/1.0",
    "mrs": "http://standards.iso.org/iso/19115/-3/mrs/1.0",
    "mco": "http://standards.iso.org/iso/19115/-3/mco/1.0",
    "mmi": "http://standards.iso.org/iso/19115/-3/mmi/1.0",
    "mrd": "http://standards.iso.org/iso/19115/-3/mrd/1.0",
    "mrc": "http://standards.iso.org/iso/19115/-3/mrc/2.0",
    "mrl": "http://standards.iso.org/iso/19115/-3/mrl/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "xlink": "http://www.w3.org/1999/xlink",
}
#: compliance.sensitivity ↔ MD_ClassificationCode (MD_SecurityConstraints.classification).
SENSITIVITY_TO_CLASSIFICATION = {
    "public": "unclassified",
    "internal": "forOfficialUseOnly",
    "restricted": "restricted",
    "confidential": "confidential",
    "secret": "secret",
}
CLASSIFICATION_TO_SENSITIVITY = {v: k for k, v in SENSITIVITY_TO_CLASSIFICATION.items()}
CODELISTS = "https://schemas.isotc211.org/19115/resources/Codelist/cat/codelists.xml"
MAX_XML_BYTES = 5 * 1024 * 1024

#: GeoCard path → ISO 19115-1 element (UML path). The single source for docs and tests.
CROSSWALK: tuple[tuple[str, str, str], ...] = (
    # (geocard path, ISO 19115-1 element, GeoCard_Explained module)
    ("id", "MD_Metadata.metadataIdentifier", "Resource Identification: Resource ID"),
    (
        "metadata.provider",
        "MD_Metadata.contact (CI_Responsibility)",
        "Resource Basis: Metadata Provider",
    ),
    (
        "metadata.created / revised",
        "MD_Metadata.dateInfo (CI_Date creation / revision)",
        "Resource Basis: Metadata Timestamp",
    ),
    ("metadata.standard", "MD_Metadata.metadataStandard", "Resource Basis"),
    (
        "metadata.scope / type",
        "MD_Metadata.metadataScope.resourceScope (MD_ScopeCode)",
        "Resource Basis",
    ),
    (
        "metadata.locale",
        "MD_Metadata.defaultLocale (PT_Locale)",
        "Multilingual: Language / Country / Encoding",
    ),
    (
        "metadata.other_locales + i18n",
        "MD_Metadata.otherLocale + PT_FreeText",
        "Multilingual: Multilingual Display",
    ),
    ("name", "MD_Identification.citation.title", "Resource Identification"),
    ("description", "MD_Identification.abstract", "Resource Description / Operator Description"),
    (
        "citation.identifiers",
        "CI_Citation.identifier (MD_Identifier)",
        "Resource Identification: Citation ID",
    ),
    ("citation.edition", "CI_Citation.edition", "Citation"),
    ("citation.dates", "CI_Citation.date (CI_Date)", "Citation"),
    (
        "citation.responsible",
        "CI_Citation.citedResponsibleParty (CI_Responsibility)",
        "Citation: Responsible Party / Contact",
    ),
    (
        "citation.online",
        "CI_Citation.onlineResource (CI_OnlineResource)",
        "Citation: Online Resource",
    ),
    (
        "citation.references",
        "MD_Identification.additionalDocumentation",
        "Citation: Bibliographic Reference",
    ),
    (
        "topic_categories",
        "MD_DataIdentification.topicCategory (MD_TopicCategoryCode)",
        "Resource Identification: Subject Category",
    ),
    (
        "tags / capabilities",
        "MD_Identification.descriptiveKeywords (MD_Keywords)",
        "Capability Tags",
    ),
    (
        "spatial.crs",
        "MD_Metadata.referenceSystemInfo (MD_ReferenceSystem)",
        "Data: Coordinate Reference System",
    ),
    (
        "spatial.bbox",
        "EX_Extent.geographicElement (EX_GeographicBoundingBox)",
        "Data: Spatiotemporal Extent",
    ),
    (
        "spatial.vertical",
        "EX_Extent.verticalElement (EX_VerticalExtent)",
        "Data: Spatiotemporal Extent",
    ),
    (
        "temporal.start / end",
        "EX_Extent.temporalElement (EX_TemporalExtent, gml:TimePeriod)",
        "Data: Spatiotemporal Extent",
    ),
    (
        "spatial.resolution",
        "MD_Identification.spatialResolution (MD_Resolution.distance)",
        "Data: Spatiotemporal Resolution",
    ),
    (
        "temporal.interval",
        "MD_Identification.temporalResolution (TM_Duration)",
        "Data: Spatiotemporal Resolution",
    ),
    (
        "size",
        "MD_DigitalTransferOptions.transferSize / MD_GridSpatialRepresentation",
        "Data: Resource Size",
    ),
    (
        "bands",
        "MD_CoverageDescription.attributeGroup.attribute (MD_Band / MI_Band)",
        "Data: Band Information",
    ),
    (
        "fields",
        "MD_FeatureCatalogueDescription (+ ISO 19110 feature catalogue)",
        "Data: Field Information",
    ),
    (
        "inputs / outputs",
        "SV_OperationMetadata.parameters (SV_Parameter, direction in/out)",
        "Operator: Input / Output Contract",
    ),
    (
        "access.protocol / endpoint",
        "SV_OperationMetadata.distributedComputingPlatform / connectPoint",
        "Operator: Protocol Endpoint",
    ),
    ("interface.type", "SV_ServiceIdentification.serviceType", "Operator Technical Contract"),
    ("execution.mode", "(GeoCard; no ISO 19119 element)", "Operator: Execution Mode"),
    (
        "inputs[].semantics / bands[].semantics",
        "(GeoCard; MD_Band.units for unit only)",
        "Variable Semantics",
    ),
    (
        "license",
        "MD_LegalConstraints.reference / useConstraints = licence",
        "Restriction: License & Copyright",
    ),
    (
        "constraints.access / use",
        "MD_LegalConstraints.accessConstraints / useConstraints (MD_RestrictionCode)",
        "Restriction Info",
    ),
    ("constraints.use_limitations", "MD_Constraints.useLimitation", "Restriction Info"),
    (
        "compliance.sensitivity",
        "MD_SecurityConstraints.classification (MD_ClassificationCode)",
        "Restriction Info",
    ),
    ("constraints.quota", "(GeoCard; no ISO element)", "Restriction: Quota & Limits"),
    ("access.auth", "(GeoCard; no ISO element)", "Restriction: Authentication & Authorization"),
    (
        "maintenance.frequency",
        "MD_MaintenanceInformation.maintenanceAndUpdateFrequency",
        "Maintenance: Update Frequency",
    ),
    (
        "maintenance.scope",
        "MD_MaintenanceInformation.maintenanceScope (MD_Scope)",
        "Maintenance: Maintenance Scope",
    ),
    (
        "maintenance.notes",
        "MD_MaintenanceInformation.maintenanceNote",
        "Maintenance: Maintenance Notes",
    ),
    (
        "distribution.distributors",
        "MD_Distribution.distributor (MD_Distributor)",
        "Distribution Info",
    ),
    (
        "distribution.formats",
        "MD_Distribution.distributionFormat (MD_Format)",
        "Distribution: Format & Media",
    ),
    (
        "distribution.transfer",
        "MD_Distribution.transferOptions (MD_DigitalTransferOptions)",
        "Distribution: Transfer Options",
    ),
    (
        "provenance.lineage",
        "MD_Metadata.resourceLineage (LI_Lineage.statement)",
        "Citation / lineage",
    ),
    ("extensions", "(GeoCard only)", "Other Extensions"),
)

for _prefix, _uri in NS.items():
    ET.register_namespace(_prefix, _uri)


class ISOMetadataError(ValueError):
    """An ISO metadata record could not be read or written."""


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
def _q(tag: str) -> str:
    prefix, local = tag.split(":")
    return f"{{{NS[prefix]}}}{local}"


def _el(parent: ET.Element, path: str, text: Any = None, **attrs: str) -> ET.Element:
    node = parent
    for tag in path.split("/"):
        node = ET.SubElement(node, _q(tag))
    for key, value in attrs.items():
        node.set(_q(key) if ":" in key else key, value)
    if text is not None:
        node.text = str(text)
    return node


def _string(parent: ET.Element, path: str, value: Any) -> None:
    if value not in (None, ""):
        _el(parent, path + "/gco:CharacterString", value)


def _code(parent: ET.Element, path: str, codelist: str, value: str | None) -> None:
    if value:
        _el(parent, path, value, codeList=f"{CODELISTS}#{codelist}", codeListValue=value)


def _member(parent: ET.Element, path: str, name: Any, type_name: Any) -> None:
    """gco:MemberName with aName and attributeType in one element."""
    member = _el(parent, path + "/gco:MemberName")
    _el(member, "gco:aName/gco:CharacterString", name)
    _el(member, "gco:attributeType/gco:TypeName/gco:aName/gco:CharacterString", type_name)


def _datetime(parent: ET.Element, path: str, value: str, date_type: str) -> None:
    ci = _el(parent, path + "/cit:CI_Date")
    tag = "gco:DateTime" if "T" in value else "gco:Date"
    _el(ci, "cit:date/" + tag, value)
    _code(ci, "cit:dateType/cit:CI_DateTypeCode", "CI_DateTypeCode", date_type)


def _party(parent: ET.Element, path: str, party: dict[str, Any], default_role: str) -> None:
    resp = _el(parent, path + "/cit:CI_Responsibility")
    _code(resp, "cit:role/cit:CI_RoleCode", "CI_RoleCode", party.get("role") or default_role)
    who = _el(
        resp,
        "cit:party/"
        + (
            "cit:CI_Organisation"
            if party.get("organisation") or not party.get("name")
            else "cit:CI_Individual"
        ),
    )
    _string(who, "cit:name", party.get("organisation") or party.get("name") or "unknown")
    if party.get("email") or party.get("url") or party.get("phone") or party.get("address"):
        contact = _el(who, "cit:contactInfo/cit:CI_Contact")
        if party.get("phone"):
            _string(contact, "cit:phone/cit:CI_Telephone/cit:number", party["phone"])
        if party.get("email") or party.get("address"):
            addr = _el(contact, "cit:address/cit:CI_Address")
            _string(addr, "cit:deliveryPoint", party.get("address"))
            _string(addr, "cit:electronicMailAddress", party.get("email"))
        if party.get("url"):
            _online(contact, "cit:onlineResource", {"url": party["url"]})
    if party.get("organisation") and party.get("name"):
        ind = _el(who, "cit:individual/cit:CI_Individual")
        _string(ind, "cit:name", party["name"])


def _online(parent: ET.Element, path: str, online: dict[str, Any]) -> None:
    res = _el(parent, path + "/cit:CI_OnlineResource")
    _string(res, "cit:linkage", online.get("url"))
    _string(res, "cit:protocol", online.get("protocol"))
    _string(res, "cit:name", online.get("name"))
    _string(res, "cit:description", online.get("description"))
    _code(
        res,
        "cit:function/cit:CI_OnLineFunctionCode",
        "CI_OnLineFunctionCode",
        online.get("function"),
    )


def _locale(parent: ET.Element, path: str, locale: dict[str, Any]) -> None:
    loc = _el(parent, path + "/lan:PT_Locale")
    _code(loc, "lan:language/lan:LanguageCode", "LanguageCode", locale.get("language"))
    _code(loc, "lan:country/lan:CountryCode", "CountryCode", locale.get("country"))
    _code(
        loc,
        "lan:characterEncoding/lan:MD_CharacterSetCode",
        "MD_CharacterSetCode",
        locale.get("encoding") or "utf8",
    )


def _license_text(license_value: Any) -> str | None:
    if isinstance(license_value, str):
        return license_value
    if isinstance(license_value, dict):
        return license_value.get("name") or license_value.get("url")
    return None


def to_iso19115_xml(card: Any, *, pretty: bool = True) -> str:
    """Encode a card as an ISO 19115-3 ``mdb:MD_Metadata`` XML document."""
    data = card.to_dict() if hasattr(card, "to_dict") else dict(card)
    ctype = str(data.get("type", "data"))
    meta = data.get("metadata") or {}
    citation = data.get("citation") or {}
    spatial = data.get("spatial") or {}
    temporal = data.get("temporal") or {}

    root = ET.Element(_q("mdb:MD_Metadata"))
    ident = _el(root, "mdb:metadataIdentifier/mcc:MD_Identifier")
    _string(ident, "mcc:code", data.get("id"))
    _string(ident, "mcc:codeSpace", "geonexus:geocard")
    if meta.get("locale"):
        _locale(root, "mdb:defaultLocale", meta["locale"])
    scope = _el(root, "mdb:metadataScope/mdb:MD_MetadataScope")
    _code(
        scope,
        "mdb:resourceScope/mcc:MD_ScopeCode",
        "MD_ScopeCode",
        meta.get("scope") or TYPE_SCOPE.get(ctype, "dataset"),
    )
    if meta.get("provider"):
        _party(root, "mdb:contact", meta["provider"], "pointOfContact")
    for date, dtype in ((meta.get("created"), "creation"), (meta.get("revised"), "revision")):
        if date:
            _datetime(root, "mdb:dateInfo", date, dtype)
    standard = _el(root, "mdb:metadataStandard/cit:CI_Citation")
    _string(standard, "cit:title", "ISO 19115-1")
    _string(standard, "cit:edition", "2014")
    profile = _el(root, "mdb:metadataProfile/cit:CI_Citation")
    _string(profile, "cit:title", "GeoCard")
    _string(profile, "cit:edition", data.get("geocard_version", "1.1"))
    for loc in meta.get("other_locales") or []:
        _locale(root, "mdb:otherLocale", loc)
    if spatial.get("crs"):
        rs = _el(
            root,
            "mdb:referenceSystemInfo/mrs:MD_ReferenceSystem/mrs:referenceSystemIdentifier/mcc:MD_Identifier",
        )
        _string(rs, "mcc:code", spatial["crs"])

    is_service = ctype in OPERATOR_TYPES
    ident_info = _el(
        root,
        "mdb:identificationInfo/"
        + ("srv:SV_ServiceIdentification" if is_service else "mri:MD_DataIdentification"),
    )
    cit = _el(ident_info, "mri:citation/cit:CI_Citation")
    _string(cit, "cit:title", data.get("name"))
    dates = citation.get("dates") or (
        [{"type": "creation", "date": meta["created"]}] if meta.get("created") else []
    )
    for d in dates:
        _datetime(cit, "cit:date", d["date"], d["type"])
    _string(cit, "cit:edition", citation.get("edition"))
    for identifier in citation.get("identifiers") or [{"code": data.get("id")}]:
        mi = _el(cit, "cit:identifier/mcc:MD_Identifier")
        _string(mi, "mcc:code", identifier.get("code"))
        _string(mi, "mcc:codeSpace", identifier.get("codespace"))
    for party in citation.get("responsible") or []:
        _party(cit, "cit:citedResponsibleParty", party, "pointOfContact")
    for online in citation.get("online") or []:
        _online(cit, "cit:onlineResource", online)
    _string(ident_info, "mri:abstract", data.get("description"))
    if (data.get("provenance") or {}).get("source"):
        _string(ident_info, "mri:credit", data["provenance"].get("provider"))
    for party in (citation.get("responsible") or [])[:1]:
        _party(ident_info, "mri:pointOfContact", party, "pointOfContact")
    if spatial.get("resolution") is not None:
        _el(
            ident_info,
            "mri:spatialResolution/mri:MD_Resolution/mri:distance/gco:Distance",
            spatial["resolution"],
            uom="m",
        )
    if temporal.get("interval"):
        _el(ident_info, "mri:temporalResolution/gco:TM_PeriodDuration", temporal["interval"])
    # ISO 19115-1:2014 moved topicCategory to MD_Identification: services may carry it too.
    for topic in data.get("topic_categories") or []:
        _el(ident_info, "mri:topicCategory/mri:MD_TopicCategoryCode", topic)
    if (
        spatial.get("bbox")
        or temporal.get("start")
        or temporal.get("end")
        or spatial.get("vertical")
    ):
        extent = _el(ident_info, "mri:extent/gex:EX_Extent")
        bbox = spatial.get("bbox")
        if bbox and len(bbox) in (4, 6):
            w, s, e, n = (
                (bbox[0], bbox[1], bbox[2], bbox[3])
                if len(bbox) == 4
                else (bbox[0], bbox[1], bbox[3], bbox[4])
            )
            box = _el(extent, "gex:geographicElement/gex:EX_GeographicBoundingBox")
            for tag, value in (("west", w), ("east", e), ("south", s), ("north", n)):
                _el(
                    box,
                    f"gex:{tag}BoundLongitude/gco:Decimal"
                    if tag in ("west", "east")
                    else f"gex:{tag}BoundLatitude/gco:Decimal",
                    value,
                )
        if temporal.get("start") or temporal.get("end"):
            period = _el(
                extent,
                "gex:temporalElement/gex:EX_TemporalExtent/gex:extent/gml:TimePeriod",
                **{"gml:id": "tp-" + re.sub(r"[^A-Za-z0-9_.-]", "-", str(data.get("id")))},
            )
            _el(
                period,
                "gml:beginPosition",
                temporal.get("start") or "",
                **({} if temporal.get("start") else {"indeterminatePosition": "unknown"}),
            )
            _el(
                period,
                "gml:endPosition",
                temporal.get("end") or "",
                **({} if temporal.get("end") else {"indeterminatePosition": "now"}),
            )
        vertical = spatial.get("vertical") or {}
        if vertical:
            vx = _el(extent, "gex:verticalElement/gex:EX_VerticalExtent")
            _el(vx, "gex:minimumValue/gco:Real", vertical.get("min"))
            _el(vx, "gex:maximumValue/gco:Real", vertical.get("max"))
    for ref in citation.get("references") or []:  # additionalDocumentation follows extent
        doc = _el(ident_info, "mri:additionalDocumentation/cit:CI_Citation")
        _string(doc, "cit:title", ref)
    maintenance = data.get("maintenance") or {}
    if maintenance:
        mm = _el(ident_info, "mri:resourceMaintenance/mmi:MD_MaintenanceInformation")
        _code(
            mm,
            "mmi:maintenanceAndUpdateFrequency/mmi:MD_MaintenanceFrequencyCode",
            "MD_MaintenanceFrequencyCode",
            maintenance.get("frequency"),
        )
        if maintenance.get("next_update"):
            _datetime(mm, "mmi:maintenanceDate", maintenance["next_update"], "nextUpdate")
        if maintenance.get("scope"):
            _code(
                mm,
                "mmi:maintenanceScope/mcc:MD_Scope/mcc:level/mcc:MD_ScopeCode",
                "MD_ScopeCode",
                maintenance["scope"],
            )
        for note in maintenance.get("notes") or []:
            _string(mm, "mmi:maintenanceNote", note)
    keywords = list(data.get("tags") or []) + [
        c["name"] if isinstance(c, dict) else str(c) for c in data.get("capabilities") or []
    ]
    if keywords:
        kw = _el(ident_info, "mri:descriptiveKeywords/mri:MD_Keywords")
        for word in dict.fromkeys(keywords):
            _string(kw, "mri:keyword", word)
    constraints = data.get("constraints") or {}
    licence = _license_text(data.get("license"))
    if licence or constraints:
        legal = _el(ident_info, "mri:resourceConstraints/mco:MD_LegalConstraints")
        for limitation in constraints.get("use_limitations") or []:
            _string(legal, "mco:useLimitation", limitation)
        if licence:
            ref = _el(legal, "mco:reference/cit:CI_Citation")
            _string(ref, "cit:title", licence)
            if isinstance(data.get("license"), dict) and data["license"].get("url"):
                _online(ref, "cit:onlineResource", {"url": data["license"]["url"]})
        for code in constraints.get("access") or []:
            _code(legal, "mco:accessConstraints/mco:MD_RestrictionCode", "MD_RestrictionCode", code)
        for code in constraints.get("use") or (["licence"] if licence else []):
            _code(legal, "mco:useConstraints/mco:MD_RestrictionCode", "MD_RestrictionCode", code)
    sensitivity = (data.get("compliance") or {}).get("sensitivity")
    if sensitivity in SENSITIVITY_TO_CLASSIFICATION:
        security = _el(ident_info, "mri:resourceConstraints/mco:MD_SecurityConstraints")
        _code(
            security,
            "mco:classification/mco:MD_ClassificationCode",
            "MD_ClassificationCode",
            SENSITIVITY_TO_CLASSIFICATION[sensitivity],
        )
    if meta.get("locale") and not is_service:  # defaultLocale exists on MD_DataIdentification only
        _locale(ident_info, "mri:defaultLocale", meta["locale"])

    if is_service:
        _el(
            ident_info,
            "srv:serviceType/gco:ScopedName",
            (data.get("interface") or {}).get("type") or "geomcp",
        )
        op = _el(ident_info, "srv:containsOperations/srv:SV_OperationMetadata")
        _string(op, "srv:operationName", data.get("id"))
        access = data.get("access") or {}
        _code(
            op,
            "srv:distributedComputingPlatform/srv:DCPList",
            "DCPList",
            "WebServices"
            if access.get("protocol") in (None, "geomcp", "https", "http")
            else access.get("protocol"),
        )
        if access.get("endpoint"):
            _online(
                op,
                "srv:connectPoint",
                {"url": access["endpoint"], "protocol": access.get("protocol")},
            )
        for direction, items in (
            ("in", data.get("inputs") or []),
            ("out", data.get("outputs") or []),
        ):
            for item in items:
                param = _el(op, "srv:parameter/srv:SV_Parameter")
                _member(param, "srv:name", item.get("name"), item.get("type") or "string")
                _el(param, "srv:direction/srv:SV_ParameterDirection", direction)
                _string(param, "srv:description", item.get("description"))
                _el(
                    param,
                    "srv:optionality/gco:Boolean",
                    "false" if item.get("required") else "true",
                )
                _el(param, "srv:repeatability/gco:Boolean", "false")

    bands = data.get("bands") or []
    if bands:
        coverage = _el(root, "mdb:contentInfo/mrc:MD_CoverageDescription")
        _el(coverage, "mrc:attributeDescription/gco:RecordType", "bands")
        group = _el(coverage, "mrc:attributeGroup/mrc:MD_AttributeGroup")
        _code(
            group,
            "mrc:contentType/mrc:MD_CoverageContentTypeCode",
            "MD_CoverageContentTypeCode",
            "physicalMeasurement",
        )
        for band in bands:
            mb = _el(group, "mrc:attribute/mrc:MD_Band")
            _member(mb, "mrc:sequenceIdentifier", band.get("name"), band.get("dtype") or "number")
            _string(mb, "mrc:description", band.get("description"))
            # MD_SampleDimension order: maxValue, minValue, units, scaleFactor, offset
            for key, tag in (("max", "mrc:maxValue/gco:Real"), ("min", "mrc:minValue/gco:Real")):
                if band.get(key) is not None:
                    _el(mb, tag, band[key])
            unit = (band.get("semantics") or {}).get("unit") or band.get("units")
            if unit:
                _el(
                    mb,
                    "mrc:units/gml:UnitDefinition/gml:identifier",
                    unit,
                    codeSpace="UCUM",
                    **{"gml:id": "u-" + re.sub(r"[^A-Za-z0-9_.-]", "-", str(band.get("name")))},
                )
            for key, tag in (
                ("scale", "mrc:scaleFactor/gco:Real"),
                ("offset", "mrc:offset/gco:Real"),
            ):
                if band.get(key) is not None:
                    _el(mb, tag, band[key])
    if data.get("fields"):
        fc = _el(root, "mdb:contentInfo/mrc:MD_FeatureCatalogueDescription")
        _el(fc, "mrc:includedWithDataset/gco:Boolean", "true")
        # Attribute-level detail belongs to an ISO 19110 feature catalogue; the card keeps it.
        _member(
            fc,
            "mrc:featureTypes/mrc:MD_FeatureTypeInfo/mrc:featureTypeName",
            data.get("id"),
            "feature",
        )

    distribution = data.get("distribution") or {}
    access = data.get("access") or {}
    if distribution or access.get("format"):
        dist = _el(root, "mdb:distributionInfo/mrd:MD_Distribution")
        formats = distribution.get("formats") or (
            [{"name": access["format"]}] if access.get("format") else []
        )
        for fmt in formats:
            mf = _el(
                dist,
                "mrd:distributionFormat/mrd:MD_Format/mrd:formatSpecificationCitation/cit:CI_Citation",
            )
            _string(mf, "cit:title", fmt.get("name"))
            _string(mf, "cit:edition", fmt.get("version"))
        for party in distribution.get("distributors") or []:
            _party(
                dist,
                "mrd:distributor/mrd:MD_Distributor/mrd:distributorContact",
                party,
                "distributor",
            )
        size = (data.get("size") or {}).get("bytes")
        for transfer in distribution.get("transfer") or ([{"size_bytes": size}] if size else []):
            to = _el(dist, "mrd:transferOptions/mrd:MD_DigitalTransferOptions")
            _string(to, "mrd:unitsOfDistribution", transfer.get("units"))
            if transfer.get("size_bytes") is not None:
                _el(to, "mrd:transferSize/gco:Real", round(transfer["size_bytes"] / 1_000_000, 6))
            for online in transfer.get("online") or []:
                _online(to, "mrd:onLine", online)
    lineage = (data.get("provenance") or {}).get("lineage")
    if lineage:
        _string(_el(root, "mdb:resourceLineage/mrl:LI_Lineage"), "mrl:statement", lineage)

    if pretty:
        ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


# --------------------------------------------------------------------------- #
# Import (ISO 19115-3 and ISO 19139)
# --------------------------------------------------------------------------- #
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(node: ET.Element | None, *path: str) -> ET.Element | None:
    """First descendant chain matching local names (namespace-agnostic)."""
    if node is None:
        return None
    current = [node]
    for name in path:
        nxt = [d for c in current for d in c.iter() if d is not c and _local(d.tag) == name]
        if not nxt:
            return None
        current = nxt[:1]
    return current[0]


def _all(node: ET.Element | None, name: str) -> list[ET.Element]:
    if node is None:
        return []
    return [d for d in node.iter() if d is not node and _local(d.tag) == name]


def _text(node: ET.Element | None) -> str | None:
    """Text of a property element: its gco:CharacterString/Decimal/... child or itself."""
    if node is None:
        return None
    for child in node.iter():
        if child.text and child.text.strip():
            return child.text.strip()
        value = child.get("codeListValue")
        if value:
            return value
    return None


def _code_value(node: ET.Element | None) -> str | None:
    if node is None:
        return None
    for child in node.iter():
        if child.get("codeListValue"):
            return child.get("codeListValue")
    return _text(node)


def _parse(xml: str | bytes) -> ET.Element:
    raw = xml.encode("utf-8") if isinstance(xml, str) else xml
    if len(raw) > MAX_XML_BYTES:
        raise ISOMetadataError(f"ISO record larger than {MAX_XML_BYTES} bytes")
    if re.search(rb"<!(DOCTYPE|ENTITY)", raw[:65536], re.I):
        raise ISOMetadataError("DTD/entity declarations are not accepted in ISO records")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ISOMetadataError(f"not well-formed XML: {exc}") from exc
    if _local(root.tag) not in ("MD_Metadata", "MI_Metadata"):
        found = _find(root, "MD_Metadata") or _find(root, "MI_Metadata")
        if found is None:
            raise ISOMetadataError(f"not an ISO metadata record (root {_local(root.tag)})")
        root = found
    return root


def _read_party(node: ET.Element) -> dict[str, Any]:
    party: dict[str, Any] = {}
    role = _code_value(_find(node, "role"))
    if role:
        party["role"] = role
    org = _find(node, "CI_Organisation", "name") or _find(node, "organisationName")
    ind = _find(node, "CI_Individual", "name") or _find(node, "individualName")
    if _text(org):
        party["organisation"] = _text(org)
    if _text(ind) and _text(ind) != party.get("organisation"):
        party["name"] = _text(ind)
    for key, tag in (
        ("email", "electronicMailAddress"),
        ("phone", "voice"),
        ("address", "deliveryPoint"),
    ):
        value = _text(_find(node, tag))
        if value:
            party[key] = value
    if "phone" not in party and _text(_find(node, "CI_Telephone", "number")):
        party["phone"] = _text(_find(node, "CI_Telephone", "number"))
    url = _text(_find(node, "CI_OnlineResource", "linkage"))
    if url:
        party["url"] = url
    return party


def _read_locale(node: ET.Element | None) -> dict[str, Any] | None:
    if node is None:
        return None
    lang = _code_value(_find(node, "LanguageCode")) or _text(_find(node, "language"))
    if not lang:
        return None
    out: dict[str, Any] = {"language": lang.lower()[:3]}
    country = _code_value(_find(node, "CountryCode"))
    if country:
        out["country"] = country.upper()
    enc = _code_value(_find(node, "MD_CharacterSetCode"))
    if enc:
        out["encoding"] = enc
    return out


def _float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def from_iso_xml(xml: str | bytes, *, card_type: str | None = None) -> dict[str, Any]:
    """Draft GeoCard 1.1 dict from an ISO 19115-3 or ISO 19139 record.

    Only values present in the record are copied — nothing is invented. Run the
    result through :func:`geonexus.geocard.generate.finalize` to fill system
    fields and get a completeness report.
    """
    root = _parse(xml)
    service = _find(root, "SV_ServiceIdentification")
    ident = service if service is not None else _find(root, "MD_DataIdentification")
    if ident is None:
        ident = _find(root, "identificationInfo")
    if ident is None:
        raise ISOMetadataError("record has no identificationInfo")
    scope = _code_value(_find(root, "MD_ScopeCode")) or _code_value(_find(root, "hierarchyLevel"))
    ctype = card_type or (
        "skill"
        if service is not None or scope == "service"
        else "model"
        if scope == "model"
        else "knowledge"
        if scope in ("nonGeographicDataset", "document")
        else "data"
    )

    file_id = _text(_find(root, "metadataIdentifier", "code")) or _text(
        _find(root, "fileIdentifier")
    )
    cit = _find(ident, "CI_Citation")
    title = _text(_find(cit, "title")) if cit is not None else None
    card: dict[str, Any] = {
        "geocard_version": "1.1",
        "id": file_id or re.sub(r"[^a-z0-9]+", "-", (title or "iso-record").lower()).strip("-"),
        "type": ctype,
        "name": title or file_id or "Untitled ISO record",
        "description": _text(_find(ident, "abstract")) or title or "",
    }

    meta: dict[str, Any] = {
        "standard": "ISO 19115-1:2014 / GeoCard 1.1",
        "scope": scope or TYPE_SCOPE.get(ctype),
    }
    contact = next((c for c in root if _local(c.tag) == "contact"), None)
    if contact is not None:
        meta["provider"] = _read_party(contact)
    for date_info in [c for c in root if _local(c.tag) in ("dateInfo", "dateStamp")]:
        value = _text(date_info)
        dtype = _code_value(_find(date_info, "CI_DateTypeCode")) or (
            "revision" if _local(date_info.tag) == "dateStamp" else None
        )
        if value and dtype in ("creation", None):
            meta.setdefault("created", value)
        elif value and dtype in ("revision", "lastUpdate", "lastRevision"):
            meta["revised"] = value
    locale = _read_locale(_find(root, "defaultLocale")) or _read_locale(
        next((c for c in root if _local(c.tag) == "language"), None)
    )
    if locale:
        charset = _code_value(next((c for c in root if _local(c.tag) == "characterSet"), None))
        if charset and "encoding" not in locale:
            locale["encoding"] = charset
        meta["locale"] = locale
    others = [
        x
        for x in (_read_locale(c) for c in root if _local(c.tag) in ("otherLocale", "locale"))
        if x
    ]
    if others:
        meta["other_locales"] = others
    card["metadata"] = {k: v for k, v in meta.items() if v}

    citation: dict[str, Any] = {}
    if cit is not None:
        ids = [
            {
                "code": _text(_find(i, "code")),
                **(
                    {"codespace": _text(_find(i, "codeSpace"))}
                    if _text(_find(i, "codeSpace"))
                    else {}
                ),
            }
            for i in _all(cit, "MD_Identifier")
            if _text(_find(i, "code"))
        ]
        if ids:
            citation["identifiers"] = ids
        edition = _text(next((c for c in cit if _local(c.tag) == "edition"), None))
        if edition:
            citation["edition"] = edition
        dates = []
        for d in [c for c in cit if _local(c.tag) == "date"]:
            value, dtype = _text(_find(d, "date")), _code_value(_find(d, "CI_DateTypeCode"))
            if value and dtype:
                dates.append({"type": dtype, "date": value})
        if dates:
            citation["dates"] = dates
        parties = [_read_party(p) for p in cit if _local(p.tag) == "citedResponsibleParty"]
        parties += [_read_party(p) for p in ident if _local(p.tag) == "pointOfContact"]
        unique: list[dict[str, Any]] = []
        for p in parties:
            if p and p not in unique:
                unique.append(p)
        if unique:
            citation["responsible"] = unique
        online = [
            {"url": _text(_find(o, "linkage"))}
            for o in _all(cit, "CI_OnlineResource")
            if _text(_find(o, "linkage"))
        ]
        if online:
            citation["online"] = online
    refs = [_text(_find(d, "title")) for d in ident if _local(d.tag) == "additionalDocumentation"]
    if [r for r in refs if r]:
        citation["references"] = [r for r in refs if r]
    if citation:
        card["citation"] = citation

    topics = [
        t for t in (_text(e) for e in _all(ident, "MD_TopicCategoryCode")) if t in TOPIC_CATEGORIES
    ]
    if topics:
        card["topic_categories"] = list(dict.fromkeys(topics))
    keywords = [k for k in (_text(e) for e in _all(ident, "keyword")) if k]
    if keywords:
        card["tags"] = list(dict.fromkeys(keywords))[:50]

    spatial: dict[str, Any] = {}
    box = _find(ident, "EX_GeographicBoundingBox")
    if box is not None:
        w, e, s, n = (
            _float(_text(_find(box, tag)))
            for tag in (
                "westBoundLongitude",
                "eastBoundLongitude",
                "southBoundLatitude",
                "northBoundLatitude",
            )
        )
        if None not in (w, e, s, n):
            spatial["bbox"] = [w, s, e, n]
            spatial["crs"] = "EPSG:4326"  # EX_GeographicBoundingBox is geographic by definition
    crs = _text(_find(root, "referenceSystemInfo", "code"))
    if crs:
        spatial["crs"] = crs if ":" in crs else f"EPSG:{crs}" if crs.isdigit() else crs
    resolution = _float(_text(_find(ident, "spatialResolution", "Distance")))
    if resolution is not None:
        spatial["resolution"] = resolution
    vx = _find(ident, "EX_VerticalExtent")
    if vx is not None:
        vmin, vmax = (
            _float(_text(_find(vx, "minimumValue"))),
            _float(_text(_find(vx, "maximumValue"))),
        )
        if vmin is not None or vmax is not None:
            spatial["vertical"] = {k: v for k, v in (("min", vmin), ("max", vmax)) if v is not None}
    if spatial:
        card["spatial"] = spatial
    temporal: dict[str, str] = {}
    for key, tag in (("start", "beginPosition"), ("end", "endPosition")):
        node = _find(ident, tag)
        value = (node.text or "").strip() if node is not None else ""
        if value:
            temporal[key] = value
    if temporal:
        card["temporal"] = temporal

    freq = _code_value(_find(ident, "MD_MaintenanceFrequencyCode"))
    if freq:
        card["maintenance"] = {"frequency": freq}
    constraints: dict[str, Any] = {}
    limitations = [t for t in (_text(e) for e in _all(ident, "useLimitation")) if t]
    if limitations:
        constraints["use_limitations"] = limitations
    for key, tag in (("access", "accessConstraints"), ("use", "useConstraints")):
        codes = [c for c in (_code_value(e) for e in _all(ident, tag)) if c]
        if codes:
            constraints[key] = list(dict.fromkeys(codes))
    legal = _find(ident, "MD_LegalConstraints")
    licence = _text(_find(legal, "reference", "title")) if legal is not None else None
    other = _text(_find(legal, "otherConstraints")) if legal is not None else None
    if licence or other:
        card["license"] = licence or other
        if constraints.get("use") == ["licence"]:
            constraints.pop("use")  # implied by the licence itself
    if constraints:
        card["constraints"] = constraints
    classification = _code_value(_find(ident, "MD_ClassificationCode"))
    if classification in CLASSIFICATION_TO_SENSITIVITY:
        card["compliance"] = {"sensitivity": CLASSIFICATION_TO_SENSITIVITY[classification]}

    bands: list[dict[str, Any]] = []
    for band in _all(root, "MD_Band") + _all(root, "MI_Band"):
        entry: dict[str, Any] = {
            "name": _text(_find(band, "sequenceIdentifier")) or f"band{len(bands) + 1}"
        }
        for key, tag in (
            ("min", "minValue"),
            ("max", "maxValue"),
            ("scale", "scaleFactor"),
            ("offset", "offset"),
        ):
            number = _float(_text(_find(band, tag)))
            if number is not None:
                entry[key] = number
        desc = _text(_find(band, "description"))
        if desc:
            entry["description"] = desc
        unit = _text(_find(band, "units"))
        if unit:
            entry["units"] = unit
        bands.append(entry)
    if bands:
        card["bands"] = bands

    if service is not None:
        inputs, outputs = [], []
        for param in _all(service, "SV_Parameter"):
            name = _text(_find(param, "aName"))
            if not name:
                continue
            ptype = _text(_find(param, "attributeType")) or "string"
            item: dict[str, Any] = {"name": name, "type": ptype}
            desc = _text(_find(param, "description"))
            if desc:
                item["description"] = desc
            direction = (_text(_find(param, "SV_ParameterDirection")) or "in").lower()
            if direction == "out":
                outputs.append(item)
            else:
                if (_text(_find(param, "optionality")) or "true").lower() in ("false", "mandatory"):
                    item["required"] = True
                inputs.append(item)
        if inputs:
            card["inputs"] = inputs
        if outputs:
            card["outputs"] = outputs
        endpoint = _text(_find(service, "connectPoint", "linkage"))
        stype = _text(_find(service, "serviceType"))
        if endpoint or stype:
            card["access"] = {k: v for k, v in (("endpoint", endpoint), ("protocol", stype)) if v}
        if stype:
            card["interface"] = {"type": stype}

    dist = _find(root, "MD_Distribution")
    if dist is not None:
        formats = [
            {"name": n}
            for n in (
                _text(_find(f, "title")) or _text(_find(f, "name")) for f in _all(dist, "MD_Format")
            )
            if n
        ]
        transfers = []
        for to in _all(dist, "MD_DigitalTransferOptions"):
            online = [
                {"url": u}
                for u in (_text(_find(o, "linkage")) for o in _all(to, "CI_OnlineResource"))
                if u
            ]
            size_mb = _float(_text(_find(to, "transferSize")))
            entry = {}
            if online:
                entry["online"] = online
            if size_mb is not None:
                entry["size_bytes"] = int(size_mb * 1_000_000)
            if entry:
                transfers.append(entry)
        distribution = {k: v for k, v in (("formats", formats), ("transfer", transfers)) if v}
        if distribution:
            card["distribution"] = distribution
        if formats and ctype in DATA_TYPES:
            card.setdefault("access", {})["format"] = formats[0]["name"]
    lineage = _text(_find(root, "LI_Lineage", "statement"))
    if lineage:
        card["provenance"] = {"lineage": lineage}
    return card
