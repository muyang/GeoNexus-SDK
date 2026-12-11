"""Small, transport-neutral planning contracts; no model, map or node execution.

Profiles describe claims, never permissions or proof. Hosts must verify results.
The optional x-geonexus.planning extension leaves the seven GeoCard types intact.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal[
    "catalogue",
    "footprint",
    "analytic_raster",
    "analytic_vector",
    "table",
    "visualization",
    "report",
]


class PlanningProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["1.0"] = "1.0"
    operation: str = Field(min_length=1, max_length=100)
    result_role: Role
    input_roles: dict[str, list[Role]] = Field(default_factory=dict)
    quantities: list[str] = Field(default_factory=list)
    units: list[str] = Field(default_factory=list)
    spatial_scope: str = ""
    temporal_scope: str = ""
    method: str = ""
    limitations: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    checks: list[
        Literal[
            "provenance",
            "artifact_hash",
            "raster_metadata",
            "statistics_arithmetic",
            "vector_features",
            "table_rows",
            "table_integrity",
        ]
    ] = Field(default_factory=list)
    table_keys: dict[str, list[str]] = Field(default_factory=dict)
    expected_rows: dict[str, int] = Field(default_factory=dict)
    numeric_bounds: dict[str, list[float]] = Field(default_factory=dict)
    claim_status: Literal["declared", "reviewed_adapter"] = "declared"


class TaskSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["1.0"] = "1.0"
    id: str
    project_id: str
    conversation_id: str
    revision: int = Field(default=1, ge=1)
    goal: str
    intent: Literal["general", "zonal_statistics", "flood_exposure"] = "general"
    user_messages: list[str] = Field(default_factory=list)
    scope: str = ""
    partition: str = ""
    time: str = ""
    event: str = ""
    evidence: dict[str, str] = Field(default_factory=dict)
    deliverables: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    status: Literal["needs_clarification", "ready", "running", "not_verified", "accepted"] = (
        "not_verified"
    )


def profile_of(card: dict, binding: dict | None = None) -> dict | None:
    """Adapter profile is bound by the host's immutable installation digest."""
    value = (binding or {}).get("planning") or card.get("x-geonexus", {}).get("planning")
    return PlanningProfile.model_validate(value).model_dump() if value else None


def check_role(upstream: dict | None, downstream: dict | None, parameter: str) -> None:
    allowed = (downstream or {}).get("input_roles", {}).get(parameter)
    if not allowed:
        return
    actual = (upstream or {}).get("result_role")
    if actual not in allowed:
        raise ValueError(
            f"{parameter}: requires {allowed}; received {actual or 'unknown'}. "
            "A footprint/catalogue is not an analytic raster."
        )
