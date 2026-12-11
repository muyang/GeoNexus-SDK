"""GeoSkill — the reusable geospatial capability unit of GeoNexus.

A Skill bundles a name, description, input/output schemas, an executable
handler and (optionally) its own GeoCard describing it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from geonexus_core.geocard.model import GeoCard


# Handler contract: ``handler(params: dict, context: SkillContext) -> dict``
Handler = Callable[[dict[str, Any], "SkillContext"], dict[str, Any]]


@dataclass
class SkillContext:
    """Execution context handed to a skill handler."""

    request_id: str | None = None
    spatial: Any | None = None
    temporal: Any | None = None
    geocards: list[GeoCard] = field(default_factory=list)
    workdir: str | None = None
    node_name: str = "local-node"
    principal: Any | None = None
    tenant: str | None = None
    credential_resolver: Any | None = None

    def result_file(self, relative: str):
        """Authenticated relative result URL; credentials stay in request headers."""
        from urllib.parse import quote

        if not self.principal or not self.request_id:
            raise PermissionError("Governed request identity required")
        path = self.resolve_path(relative)
        if not path.is_file():
            raise FileNotFoundError(relative)
        return {
            "href": "/operations/results/"
            + quote(self.request_id, safe="")
            + "/files/"
            + quote(relative, safe="/"),
            "bytes": path.stat().st_size,
        }

    def resolve_path(self, relative: str):
        from pathlib import Path

        from ..operations.identity import safe_child

        if self.workdir is None:
            raise PermissionError("No invocation workspace")
        return safe_child(Path(self.workdir), relative)

    def credential(self, resource: str, reference: str):
        if self.principal is None or self.credential_resolver is None:
            raise PermissionError("Tenant credential resolver unavailable")
        return self.credential_resolver(self.principal, resource, reference)


@dataclass
class Skill:
    """A reusable geospatial capability.

    Attributes:
        name: Unique skill name, e.g. ``ndvi-analysis``.
        description: Human-readable description.
        input_schema: JSON-schema-like declaration of inputs.
        output_schema: JSON-schema-like declaration of outputs.
        handler: Callable ``(params, context) -> dict`` performing the work.
        geocard: Optional GeoCard describing this skill as an asset.
    """

    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    handler: Handler | None = None
    geocard: GeoCard | None = None
    # Origin metadata (e.g. "mcp:<tool>") for imported skills.
    mcp_source: str | None = None

    def describe(self) -> dict[str, Any]:
        """Serialize the skill for GeoMCP ``geo.describe`` / capabilities."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "geocard_id": self.geocard.id if self.geocard else None,
        }

    def validate_inputs(self, params: dict[str, Any]) -> list[str]:
        """Return a list of missing required input keys (empty when valid)."""
        required = self.input_schema.get("required", []) if self.input_schema else []
        return [key for key in required if key not in params]
