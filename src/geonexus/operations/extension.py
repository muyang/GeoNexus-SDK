"""``operations`` profile for GeoMCP nodes: identity, tenancy, quota, settlement.

Built-in :class:`~geonexus.geomcp.extensions.GeoMCPExtension` (docs/LAYERING.md).
Configure with ``server.configure_extension("operations", governance=NodeGovernance(...))``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..geomcp.extensions import GeoMCPExtension

#: Methods metered and settled by node governance.
GOVERNED_METHODS = frozenset({"geo.execute", "geo.invoke"})


class OperationsExtension(GeoMCPExtension):
    name = "operations"
    options = ("governance",)
    governance: Any = None

    def enabled(self) -> bool:
        return self.governance is not None

    def wrap(self, method: str, params: Any, call: Callable[[Any], dict[str, Any]]) -> Any:
        if self.governance is None or method not in GOVERNED_METHODS:
            return call(params)
        return self.governance.run(method, params, call)

    def capability_details(self) -> dict[str, Any]:
        return {"quota_authority": "resource_owner", "identity": "node_local"}
