"""Bounded resource discovery and reviewable generated node projects."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..registration import make_draft
from .factory import bounded_file
from .models import Inventory, ResourceSpec


def scan_files(root, *, max_files=100):
    root = Path(root).resolve()
    if not root.is_dir() or not 1 <= max_files <= 1000:
        raise ValueError("Select an existing resource directory and bounded file count")
    resources: list[ResourceSpec] = []
    visited = 0
    for path in root.rglob("*"):
        visited += 1
        if visited > 10_000:
            raise ValueError("Scan budget exceeded; select a narrower resource root")
        if (
            path.is_symlink()
            or not path.is_file()
            or path.suffix.lower() not in {".geojson", ".csv"}
        ):
            continue
        if len(resources) >= max_files:
            raise ValueError("Resource count exceeds scan budget")
        relative = path.relative_to(root).as_posix()
        slug = re.sub(r"[^A-Za-z0-9._-]", "-", path.stem)[:70] or "dataset"
        identity = "data." + slug + "." + hashlib.sha256(relative.encode()).hexdigest()[:10]
        resources.append(
            ResourceSpec(
                resource_id=identity,
                kind="data",
                adapter="geojson" if path.suffix.lower() == ".geojson" else "csv",
                name=path.stem,
                description="Local file selected for provider review",
                path=relative,
            )
        )
    return sorted(resources, key=lambda resource: resource.resource_id)


def resource_from_metadata(kind, metadata, *, adapter="catalog", operation=None, **overrides):
    """Reuse existing STAC/MCP/OGC/OpenAPI import; never infer executable code."""
    draft = make_draft(metadata, kind, operation=operation)
    card = draft["card"]
    extension = card.get("x-geonexus") or {}
    provenance = card.get("provenance") or {}
    base = dict(
        resource_id=card["id"],
        kind=card["type"],
        adapter=adapter,
        name=card["name"],
        description=card["description"],
        version=extension.get("revision"),
        license=card.get("license"),
        provider=provenance.get("provider"),
        source=provenance.get("source"),
        endpoint=(card.get("access") or {}).get("endpoint"),
        input_schema=extension.get("input_schema"),
        output_schema=extension.get("output_schema"),
        metadata={
            k: card[k]
            for k in ("spatial", "temporal", "bands", "inputs", "outputs", "capabilities", "tags")
            if k in card
        },
    )
    base.update(overrides)
    return ResourceSpec.model_validate(base)


def generate_project(inventory: Inventory, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(exist_ok=False)
    (output / "inventory.json").write_text(inventory.model_dump_json(indent=2), encoding="utf-8")
    issues: list[dict[str, Any]] = []
    for r in inventory.resources:
        if not r.license:
            issues.append({"resource_id": r.resource_id, "code": "license_required"})
        if not r.version:
            issues.append({"resource_id": r.resource_id, "code": "provider_release_required"})
        if not r.provider or not r.source:
            issues.append({"resource_id": r.resource_id, "code": "provenance_required"})
        if r.adapter in {"geojson", "csv"}:
            try:
                from .factory import FactoryNode

                assert r.path is not None
                raw = bounded_file(Path(inventory.resource_root), r.path, inventory.max_file_bytes)
                FactoryNode._parse(r, raw)
            except ValueError:
                issues.append(
                    {"resource_id": r.resource_id, "code": "local_asset_unavailable_or_over_budget"}
                )
        if r.adapter in {"python", "http-json"}:
            from ..remediation.toolkit import schema_errors

            for direction in ("input_schema", "output_schema"):
                schema = getattr(r, direction)
                errors = schema_errors(schema)
                if schema is None or errors or schema.get("type") != "object":
                    issues.append(
                        {
                            "resource_id": r.resource_id,
                            "code": "execution_schema_invalid",
                            "direction": direction,
                            "errors": errors,
                        }
                    )
        if r.adapter == "catalog":
            issues.append(
                {"resource_id": r.resource_id, "code": "execution_binding_not_configured"}
            )
    (output / "readiness-gaps.json").write_text(json.dumps(issues, indent=2), encoding="utf-8")
    (output / "README.md").write_text(
        "# Generated GeoNode project\n\nProvider review required. Missing license, release and source stay unknown.\n"
        "Set GEONEXUS_NODE_API_KEY privately; never add it to inventory.json.\n\n"
        "Run: python -m geonexus.node_factory inspect inventory.json --output first-assessment\n"
        "Serve: python -m geonexus.node_factory serve inventory.json\n\n"
        "Python handlers require a trusted embedding application; no import/eval from config.\n"
        "Discovery/build does not broadcast, approve or execute remote jobs.\n",
        encoding="utf-8",
    )
    return {"resources": len(inventory.resources), "gaps": len(issues), "output": str(output)}
