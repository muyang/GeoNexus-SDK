"""Compatibility shim — the implementation lives in ``geonexus_core.geomcp.models``.

Existing imports (``from geonexus.geomcp.models import X``) keep resolving to the same
objects; the full SDK imports the core package directly. The names are
listed explicitly (not copied at runtime) so type checkers can see them.
"""

from geonexus_core.geomcp.models import (  # noqa: F401
    Any,
    BaseModel,
    DescribeParams,
    ExecuteParams,
    Field,
    GeoMCPError,
    GeoMCPRequest,
    GeoMCPResponse,
    InvokeParams,
    Literal,
    PlanParams,
    SpatialContext,
    TemporalContext,
    annotations,
)

__all__ = [
    "Any",
    "BaseModel",
    "DescribeParams",
    "ExecuteParams",
    "Field",
    "GeoMCPError",
    "GeoMCPRequest",
    "GeoMCPResponse",
    "InvokeParams",
    "Literal",
    "PlanParams",
    "SpatialContext",
    "TemporalContext",
    "annotations",
]
