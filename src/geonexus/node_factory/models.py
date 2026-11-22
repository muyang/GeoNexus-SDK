"""Explicit resource inventory; no executable code or credentials in metadata."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator

from ..admission.models import Envelope, NodeDeclaration, Publication
from ..registration import _contains_secret, safe_url


class ResourceSpec(Envelope):
    resource_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,159}$")
    kind: Literal["data", "skill", "model", "compute"]
    adapter: Literal["geojson", "csv", "python", "http-json", "local-compute", "catalog"]
    name: str
    description: str
    version: str | None = None
    license: str | None = None
    provider: str | None = None
    source: str | None = None
    path: str | None = None
    endpoint: str | None = None
    handler: str | None = None
    credential_ref: str | None = None
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    visibility: Literal["public", "restricted", "sensitive", "secret"] = "restricted"
    publication: Publication = Field(default_factory=Publication)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def coherent(self):
        allowed = {
            "geojson": {"data"},
            "csv": {"data"},
            "python": {"skill", "model"},
            "http-json": {"skill", "model"},
            "local-compute": {"compute"},
            "catalog": {"data", "skill", "model", "compute"},
        }
        if self.kind not in allowed[self.adapter]:
            raise ValueError("Adapter does not implement this resource kind")
        if _contains_secret(self.metadata):
            raise ValueError("Metadata cannot contain credentials")
        if self.endpoint:
            safe_url(self.endpoint)
        if self.source and self.source.startswith(("http://", "https://")):
            safe_url(self.source)
        if self.adapter in {"geojson", "csv"} and not self.path:
            raise ValueError("Local data needs a path")
        if self.adapter == "python" and not self.handler:
            raise ValueError("Python resources need an explicitly registered handler name")
        if self.adapter == "http-json":
            if not self.endpoint:
                raise ValueError("HTTP resource needs an endpoint")
            safe_url(self.endpoint)
        protected = {
            "id",
            "type",
            "name",
            "description",
            "access",
            "license",
            "provenance",
            "runtime",
            "geocard_version",
            "x-geonexus",
        }
        if protected.intersection(self.metadata):
            raise ValueError("Use explicit descriptor fields for identity, access and provenance")
        return self


class Inventory(Envelope):
    schema_version: Literal["node-inventory/1.0"] = "node-inventory/1.0"
    node: NodeDeclaration
    revision: int = Field(default=1, ge=1)
    resource_root: str
    max_file_bytes: int = Field(default=2_000_000, ge=1, le=100_000_000)
    timeout_seconds: float = Field(default=15, gt=0, le=300)
    max_concurrency: int = Field(default=1, ge=1, le=64)
    allowed_http_endpoints: list[str] = Field(default_factory=list)
    resources: list[ResourceSpec] = Field(max_length=1000)

    @model_validator(mode="after")
    def unique(self):
        ids = [r.resource_id for r in self.resources]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate resource IDs")
        for url in self.allowed_http_endpoints:
            safe_url(url)
        for resource in self.resources:
            if (
                resource.adapter == "http-json"
                and resource.endpoint not in self.allowed_http_endpoints
            ):
                raise ValueError("HTTP execution endpoint is not explicitly allowlisted")
        if not Path(self.resource_root).is_dir():
            raise ValueError("Resource root must be an existing directory")
        return self
