"""Automatic GeoCard generation from any source (onboarding profile).

``generate(source)`` turns a raster, GeoJSON, CSV, URL, STAC item, OpenAPI
operation, MCP tool, OGC process, ISO 19115/19139 record or an existing card
into a GeoCard 1.1 draft::

    extract (observed facts only) → build draft → finalize (Core) → assess (Core)

Extractors copy what a source states and never invent values; everything the
tools fill is listed in ``GenerationResult.filled``. This module is a Profile
(L1): it may use probing (httpx), rasterio and the registration tooling. The
Core part — :func:`geonexus.geocard.enrich.finalize` and
:func:`geonexus.geocard.profile.assess` — stays dependency-light.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..geocard.enrich import finalize
from ..geocard.profile import ProfileReport, assess

MAX_SOURCE_BYTES = 200 * 1024 * 1024


@dataclass
class GenerationResult:
    card: dict[str, Any]
    source_kind: str
    report: ProfileReport
    filled: list[str] = field(default_factory=list)
    suggestions: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_kind": self.source_kind,
            "card": self.card,
            "filled": self.filled,
            "suggestions": self.suggestions,
            "warnings": self.warnings,
            "profile": self.report.to_dict(),
        }


# --------------------------------------------------------------------------- #
# Extractors — observed facts only
# --------------------------------------------------------------------------- #
_INT = re.compile(r"^[+-]?\d+$")
_FLOAT = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?")


def _value_type(values: list[Any]) -> str:
    kinds = set()
    for v in values:
        if v is None or v == "":
            continue
        if isinstance(v, bool):
            kinds.add("boolean")
        elif isinstance(v, int):
            kinds.add("integer")
        elif isinstance(v, float):
            kinds.add("float")
        elif isinstance(v, (dict, list)):
            kinds.add("object")
        else:
            text = str(v).strip()
            kinds.add(
                "integer"
                if _INT.match(text)
                else "float"
                if _FLOAT.match(text)
                else "date"
                if _DATE.match(text)
                else "string"
            )
    if kinds <= {"integer"} and kinds:
        return "integer"
    if kinds <= {"integer", "float"} and kinds:
        return "float"
    return next(iter(kinds)) if len(kinds) == 1 else "string"


def _fields_from_rows(rows: list[dict[str, Any]], names: list[str]) -> list[dict[str, Any]]:
    out = []
    for name in names:
        values = [r.get(name) for r in rows]
        spec: dict[str, Any] = {"name": name, "type": _value_type(values)}
        if any(v in (None, "") for v in values):
            spec["nullable"] = True
        out.append(spec)
    return out


def _geojson_facts(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    feats = data.get("features", [data] if data.get("type") == "Feature" else [])
    props = [f.get("properties") or {} for f in feats[:5000] if isinstance(f, dict)]
    names = list(dict.fromkeys(k for p in props for k in p))
    geoms = {
        str(t)
        for f in feats[:5000]
        if isinstance(f, dict) and (t := (f.get("geometry") or {}).get("type"))
    }
    facts: dict[str, Any] = {"features": len(feats), "fields": _fields_from_rows(props, names)}
    if geoms:
        facts["fields"].append(
            {"name": "geometry", "type": "geometry", "description": "/".join(sorted(geoms))}
        )
    crs = ((data.get("crs") or {}).get("properties") or {}).get("name")
    facts["crs"] = "EPSG:4326" if not crs or "CRS84" in str(crs) or "4326" in str(crs) else crs
    return facts


def _csv_facts(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        delim = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        delim = ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    rows = []
    for i, row in enumerate(reader):
        if i >= 5000:
            break
        rows.append(row)
    total = sum(1 for _ in csv.reader(io.StringIO(text), delimiter=delim)) - 1
    names = [n.strip() for n in reader.fieldnames or [] if n]
    return {"features": max(total, 0), "fields": _fields_from_rows(rows, names)}


def _resolution_metres(meta: dict[str, Any]) -> float | None:
    """GeoCard ``spatial.resolution`` is in metres; geographic CRSs report degrees.

    Degrees are converted at the extent's mean latitude (an approximation that
    the caller reports as a warning); projected CRSs are assumed to be metric.
    """
    import math

    res = meta.get("resolution")
    if not res:
        return None
    value = abs(float(res[0]))
    crs = str(meta.get("crs") or "")
    if crs in {"EPSG:4326", "EPSG:4258", "EPSG:4269", "EPSG:4490", "OGC:CRS84"} or (
        "+proj=longlat" in crs
    ):
        _, south, _, north = meta["bounds"]
        lat = math.radians((south + north) / 2)
        value = value * 111_320 * max(math.cos(lat), 0.01)
    return float(f"{value:.3g}")


def _raster_facts(path: Path) -> dict[str, Any]:
    from ..metadata import inspect_raster

    meta = inspect_raster(path)
    facts: dict[str, Any] = {
        "size": {"width": meta["width"], "height": meta["height"], "bytes": path.stat().st_size},
        "bands": [],
        "crs": meta["crs"],
        "bbox": meta["bounds"],
        "resolution": _resolution_metres(meta),
        "driver": meta.get("driver"),
    }
    try:
        import rasterio

        with rasterio.open(path) as src:
            for i, band in enumerate(meta["bands"], start=1):
                entry = {k: v for k, v in band.items() if v is not None}
                if src.nodata is not None:
                    entry["nodata"] = float(src.nodata)
                scales, offsets = src.scales, src.offsets
                if scales and scales[i - 1] not in (None, 1.0):
                    entry["scale"] = float(scales[i - 1])
                if offsets and offsets[i - 1] not in (None, 0.0):
                    entry["offset"] = float(offsets[i - 1])
                if src.units and src.units[i - 1]:
                    entry["units"] = src.units[i - 1]
                facts["bands"].append(entry)
    except Exception:  # noqa: BLE001 - band detail is best effort, never invented
        facts["bands"] = [{k: v for k, v in b.items() if v is not None} for b in meta["bands"]]
    return facts


def _factual_description(kind: str, card: dict[str, Any], facts: dict[str, Any]) -> str:
    """One sentence built from observed facts only (never an invented purpose)."""
    label = {
        "raster": "Raster dataset",
        "geojson": "Vector dataset (GeoJSON)",
        "csv": "Tabular dataset (CSV)",
    }.get(kind, "Resource")
    parts = []
    size = card.get("size") or {}
    if size.get("width") and size.get("height"):
        parts.append(f"{size['width']}x{size['height']} cells")
    if facts.get("bands"):
        parts.append(f"{len(facts['bands'])} band(s)")
    if facts.get("features") is not None:
        parts.append(f"{facts['features']} feature(s)")
    if facts.get("fields"):
        parts.append(f"{len(facts['fields'])} field(s)")
    crs = (card.get("spatial") or {}).get("crs")
    if crs:
        parts.append(f"CRS {crs}")
    return f"{label}: " + ", ".join(parts) + "." if parts else f"{label}."


def _detect(source: Any) -> str:
    if isinstance(source, dict):
        if "geocard_version" in source:
            return "geocard"
        if source.get("stac_version"):
            return "stac"
        if source.get("openapi"):
            return "openapi"
        if "inputSchema" in source:
            return "mcp-tool"
        if "inputs" in source and "outputs" in source and "id" in source:
            return "ogc-process"
        return "descriptor"
    text = str(source)
    if re.match(r"^https?://", text, re.I):
        return "url"
    path = Path(text).expanduser()
    suffix = path.suffix.lower()
    if suffix in (".tif", ".tiff"):
        return "raster"
    if suffix in (".geojson",):
        return "geojson"
    if suffix in (".csv", ".tsv"):
        return "csv"
    if suffix == ".xml":
        return "iso"
    if suffix in (".yaml", ".yml"):
        return "file-card"
    if suffix == ".json":
        try:
            head = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "file"
        if isinstance(head, dict) and head.get("type") in ("Feature", "FeatureCollection"):
            return "geojson"
        return "json:" + _detect(head)
    return "file"


def _apply_facts(card: dict[str, Any], facts: dict[str, Any]) -> list[str]:
    filled = []
    spatial = card.setdefault("spatial", {})
    for key in ("crs", "bbox", "resolution"):
        if facts.get(key) is not None and not spatial.get(key):
            value = facts[key]
            if key == "bbox":
                value = [round(float(v), 8) for v in value]
            spatial[key] = value
            filled.append(f"spatial.{key}")
    if not spatial:
        card.pop("spatial")
    if facts.get("size"):
        card["size"] = {**facts["size"], **(card.get("size") or {})}
        filled.append("size")
    elif facts.get("features") is not None:
        card.setdefault("size", {})["features"] = facts["features"]
        filled.append("size.features")
    for key in ("bands", "fields"):
        if facts.get(key) and not card.get(key):
            card[key] = facts[key]
            filled.append(key)
    return filled


def generate(
    source: Any,
    *,
    overrides: dict[str, Any] | None = None,
    operation: str | None = None,
    card_type: str | None = None,
    provider: Any = None,
    language: str = "eng",
    country: str | None = None,
    node_url: str | None = None,
    accept_suggestions: bool = False,
    now: str | None = None,
) -> GenerationResult:
    """Generate a GeoCard 1.1 draft from any supported source.

    ``overrides`` are declared values (id, name, description, license, tags,
    provider, ...): they win over extracted facts and are never reported as
    filled.
    """
    overrides = dict(overrides or {})
    kind = _detect(source)
    warnings: list[str] = []
    filled: list[str] = []
    if kind.startswith("json:"):
        source = json.loads(Path(str(source)).expanduser().read_text(encoding="utf-8"))
        kind = kind[5:]

    if isinstance(source, (str, Path)) and kind not in ("url",):
        path = Path(str(source)).expanduser()
        if path.exists() and path.stat().st_size > MAX_SOURCE_BYTES and kind not in ("raster",):
            raise ValueError(f"{path} is larger than {MAX_SOURCE_BYTES} bytes")

    if kind == "geocard":
        card = json.loads(json.dumps(source))
    elif kind == "file-card":
        from geonexus_core.geocard.loader import load_geocard_dict


        card = load_geocard_dict(str(source), validate=False)
    elif kind == "iso":
        from ..geocard.iso19115 import from_iso_xml

        card = from_iso_xml(Path(str(source)).expanduser().read_bytes(), card_type=card_type)
    elif kind in ("stac", "openapi", "mcp-tool", "ogc-process", "descriptor"):
        from ..registration import make_draft

        reg_kind = (
            "data"
            if kind == "stac" or card_type == "data"
            else ("model" if card_type == "model" else "operator")
        )
        card = make_draft(source, reg_kind, operation=operation)
    else:
        from .build import build_card
        from .probe import probe_target

        probe = probe_target(str(source))
        card, probe_warnings = build_card(probe, overrides)
        warnings.extend(probe_warnings)
        if not overrides.get("provider") and (card.get("provenance") or {}).get("provider") == (
            "geonexus-register"
        ):
            # build_card's placeholder names the tool, not the resource provider.
            card["provenance"].pop("provider")
        placeholder = not overrides.get("description") and not probe.facts.get("description")
        path = Path(str(source)).expanduser()
        try:
            if kind == "raster":
                facts = _raster_facts(path)
                warnings = [w for w in warnings if "rasterio" not in w]
                if str(facts.get("crs")) in {"EPSG:4326", "EPSG:4258", "EPSG:4269", "EPSG:4490"}:
                    warnings.append(
                        "spatial.resolution converted from degrees to metres at the mean "
                        "latitude (approximate)"
                    )
            elif kind == "geojson":
                facts = _geojson_facts(path)
            elif kind == "csv":
                facts = _csv_facts(path)
            else:
                facts = {}
            filled += _apply_facts(card, facts)
            if placeholder:
                # Observed facts only; a human still has to write the real abstract.
                card["description"] = _factual_description(kind, card, facts)
                filled.append("description")
                warnings.append("description is a factual summary; write a real abstract")
            if facts.get("bands") and card.get("access", {}).get("format") is None:
                card.setdefault("access", {})["format"] = facts.get("driver") or "GeoTIFF"
        except ImportError as exc:
            warnings.append(f"Detailed inspection skipped ({exc}); install the [geo] extra.")
        except (OSError, ValueError) as exc:
            warnings.append(f"Detailed inspection failed: {exc}")

    if card_type and card.get("type") != card_type:
        card["type"] = card_type
    for key, value in overrides.items():
        if key in ("provider", "sensitivity", "crs"):
            continue  # consumed by build_card / finalize
        card[key] = value
    card, finalized, suggestions = finalize(
        card,
        provider=provider or overrides.get("provider"),
        language=language,
        country=country,
        node_url=node_url,
        now=now,
        accept_suggestions=accept_suggestions,
    )
    filled += finalized
    from geonexus_core.geocard.model import GeoCard


    clean = GeoCard.model_validate(card).to_dict()
    report = assess(clean)
    return GenerationResult(clean, kind, report, filled, suggestions, warnings)
