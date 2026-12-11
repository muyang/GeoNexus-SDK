"""GeoCard enrichment: fill system and derivable fields (Core, stdlib only).

Used by every generation path (``geonexus.register.generate``), by node
advertising and by the revision tool. The pipeline it belongs to:

``generate(source)`` turns a raster, GeoJSON, CSV, URL, STAC item, OpenAPI
operation, MCP tool, OGC process, ISO 19115/19139 record or an existing card
into a GeoCard 1.1 draft::

    extract (observed facts only)  →  build draft  →  finalize  →  assess

``finalize`` is the single place where system and derivable fields are filled
(metadata provider/timestamps, locale, encoding, scope, citation id,
responsible party from provenance...). Two rules hold throughout:

1. **Observed or declared, never invented.** Extractors copy what the source
   states. Heuristic values (e.g. subject categories inferred from keywords)
   are returned as *suggestions* and written only with ``accept_suggestions``.
2. **Everything filled is reported.** ``GenerationResult.filled`` lists every
   path the tools wrote, so a reviewer sees what a human never looked at.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from geonexus_core.geocard.codelists import DATA_TYPES, OPERATOR_TYPES, TYPE_SCOPE


STANDARD = "ISO 19115-1:2014 / GeoCard 1.1"

#: Keyword → MD_TopicCategoryCode, for *suggestions* only.
_TOPIC_HINTS: tuple[tuple[str, str], ...] = (
    (r"\b(dem|dsm|elevation|terrain|slope|aspect|hillshade|bathymetr)", "elevation"),
    (r"\b(ndvi|evi|vegetation|forest|biodiversit|species|habitat|wildlife|bird)", "biota"),
    (
        r"\b(land ?cover|land ?use|imagery|sentinel|landsat|orthophoto|basemap|satellite)",
        "imageryBaseMapsEarthCover",
    ),
    (r"\b(river|lake|wetland|hydro|water|flood plain|watershed|catchment)", "inlandWaters"),
    (
        r"\b(climate|temperature|precipitation|rainfall|weather|meteorolog|atmospher|enso)",
        "climatologyMeteorologyAtmosphere",
    ),
    (r"\b(ocean|sea|marine|coast|tide)", "oceans"),
    (r"\b(road|rail|transport|traffic|airport|port|shipping)", "transportation"),
    (r"\b(population|census|demograph|poverty|sdg)", "society"),
    (r"\b(boundar|admin(istrative)?|border|country|province)", "boundaries"),
    (r"\b(soil|geolog|mineral|seism|geophys)", "geoscientificInformation"),
    (r"\b(crop|agricultur|farm|irrigation|yield)", "farming"),
    (r"\b(disaster|earthquake|landslide|wildfire|hazard|drought)", "disaster"),
    (r"\b(building|urban|infrastructure|construction)", "structure"),
    (r"\b(cadastr|parcel|zoning|planning)", "planningCadastre"),
    (r"\b(pollution|emission|degradation|environment)", "environment"),
)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _party(value: Any, role: str) -> dict[str, Any] | None:
    if not value:
        return None
    if isinstance(value, dict):
        return {"role": role, **{k: v for k, v in value.items() if v}}
    text = str(value)
    if "@" in text and " " not in text:
        return {"role": role, "email": text}
    return {"role": role, "organisation": text}


def suggest_topics(card: dict[str, Any]) -> list[str]:
    """Heuristic MD_TopicCategoryCode suggestions from name/description/tags/bands."""
    text = " ".join(
        [str(card.get("name", "")), str(card.get("description", ""))]
        + [str(t) for t in card.get("tags") or []]
        + [str(c.get("name") if isinstance(c, dict) else c) for c in card.get("capabilities") or []]
        + [str(b.get("name", "")) for b in card.get("bands") or []]
    ).lower()
    found = [topic for pattern, topic in _TOPIC_HINTS if re.search(pattern, text)]
    return list(dict.fromkeys(found))[:3]


def finalize(
    card: Any,
    *,
    provider: Any = None,
    language: str = "eng",
    country: str | None = None,
    encoding: str = "utf8",
    node_url: str | None = None,
    now: str | None = None,
    accept_suggestions: bool = False,
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Fill system and derivable fields; return ``(card, filled_paths, suggestions)``.

    Existing values are never overwritten. ``provider`` is the *metadata*
    provider (who maintains this card): a name, an e-mail or a party dict.
    """
    data = json.loads(json.dumps(card.to_dict() if hasattr(card, "to_dict") else card))
    now = now or _now()
    filled: list[str] = []
    suggestions: dict[str, Any] = {}
    ctype = str(data.get("type", "data"))

    def put(container: dict[str, Any], key: str, value: Any, path: str) -> None:
        if value not in (None, "", [], {}) and container.get(key) in (None, "", [], {}):
            container[key] = value
            filled.append(path)

    if data.get("geocard_version") != "1.1":
        data["geocard_version"] = "1.1"
        filled.append("geocard_version")

    meta = data.setdefault("metadata", {})
    prov = data.get("provenance") or {}
    put(
        meta,
        "provider",
        _party(provider, "pointOfContact") or _party(prov.get("provider"), "pointOfContact"),
        "metadata.provider",
    )
    put(meta, "created", now, "metadata.created")
    put(meta, "standard", STANDARD, "metadata.standard")
    put(meta, "scope", TYPE_SCOPE.get(ctype), "metadata.scope")
    locale = meta.setdefault("locale", {})
    put(locale, "language", language, "metadata.locale.language")
    put(locale, "country", country, "metadata.locale.country")
    put(locale, "encoding", encoding, "metadata.locale.encoding")

    legacy = data.get("x-geonexus") or {}
    citation = data.setdefault("citation", {})
    # x-geonexus.revision identifies the resource revision = ISO CI_Citation.edition.
    put(citation, "edition", legacy.get("revision"), "citation.edition")
    columns = legacy.get("columns")
    if isinstance(columns, list) and not data.get("fields"):
        fields = [
            {"name": c}
            if isinstance(c, str)
            else {k: v for k, v in c.items() if k in ("name", "type", "description", "unit")}
            for c in columns
            if isinstance(c, str) or (isinstance(c, dict) and c.get("name"))
        ]
        put(data, "fields", fields, "fields")
    put(
        citation,
        "identifiers",
        [{"code": str(data.get("id")), "codespace": node_url or "geonexus:geocard"}],
        "citation.identifiers",
    )
    put(
        citation,
        "dates",
        [{"type": "creation", "date": meta.get("created") or now}],
        "citation.dates",
    )
    put(
        citation,
        "responsible",
        [p for p in [_party(prov.get("provider"), "resourceProvider")] if p],
        "citation.responsible",
    )
    access = data.get("access") or {}
    if access.get("endpoint") and re.match(r"^https?://", str(access["endpoint"])):
        put(
            citation,
            "online",
            [
                {
                    "url": access["endpoint"],
                    "protocol": access.get("protocol"),
                    "function": "information",
                }
            ],
            "citation.online",
        )
    for key in [k for k, v in citation.items() if v in (None, "", [], {})]:
        citation.pop(key)
    if not citation:
        data.pop("citation")

    if ctype in OPERATOR_TYPES and not (data.get("execution") or {}).get("mode"):
        suggestions["execution.mode"] = "sync"
    if (
        ctype in DATA_TYPES
        and data.get("access", {}).get("format")
        and not data.get("distribution")
    ):
        data["distribution"] = {"formats": [{"name": data["access"]["format"]}]}
        filled.append("distribution.formats")
    if not data.get("topic_categories"):
        topics = suggest_topics(data)
        if topics:
            suggestions["topic_categories"] = topics
    if accept_suggestions:
        if "topic_categories" in suggestions:
            data["topic_categories"] = suggestions.pop("topic_categories")
            filled.append("topic_categories")
        if "execution.mode" in suggestions:
            data.setdefault("execution", {})["mode"] = suggestions.pop("execution.mode")
            filled.append("execution.mode")
    return data, filled, suggestions
