"""``contract-binding`` extension (L2, experimental) for GeoMCP nodes.

A ``geo.execute`` that declares ``contract_binding`` must pass the GAAG
ContractGate (semantic similarity + contract consistency). Unverifiable is
rejected exactly like failed: a binding is an authorization claim.
Configure with ``server.configure_extension("contract-binding", registry=...)``.
"""

from __future__ import annotations

from typing import Any

from ..geomcp.extensions import ExecutionState, GeoMCPExtension
from geonexus_core.geomcp.models import ExecuteParams

from geonexus_core.geomcp.protocol import CONTRACT_BINDING_REJECTED, GeoMCPProtocolError



class ContractBindingExtension(GeoMCPExtension):
    name = "contract-binding"
    options = ("registry",)
    registry: Any = None

    def __init__(self, **options: Any) -> None:
        self._gate: Any | None = None
        super().__init__(**options)

    def enabled(self) -> bool:
        return self.registry is not None

    def admit(self, params: ExecuteParams, state: ExecutionState) -> dict[str, Any] | None:
        if params.contract_binding:
            self.enforce(params)
        return None

    def enforce(self, params: ExecuteParams) -> None:
        from . import ContractGate

        binding = params.contract_binding
        if self.registry is None:
            raise GeoMCPProtocolError(
                CONTRACT_BINDING_REJECTED,
                f"contract_binding '{binding}' declared but this node has no GAAG registry",
                {"contract_id": binding, "reason": "no_gaag_registry"},
            )
        contract = self.registry.get(binding)
        if contract is None:
            raise GeoMCPProtocolError(
                CONTRACT_BINDING_REJECTED,
                f"GAAG contract not found: {binding}",
                {"contract_id": binding, "reason": "contract_not_found"},
            )
        if self._gate is None:
            self._gate = ContractGate()
        # 意图文本 = 技能名 + 参数值（词面相似度对确定性嵌入是可复现的）
        query_text = " ".join([params.skill, *(str(v) for v in list(params.params.values())[:8])])
        spatial = params.spatial
        temporal = params.temporal
        result = self._gate.gate(
            contract,
            query_text,
            bbox=spatial.bbox if spatial else None,
            crs=spatial.crs if spatial else None,
            start=temporal.start if temporal else None,
            end=temporal.end if temporal else None,
        )
        if not result.passed:
            raise GeoMCPProtocolError(
                CONTRACT_BINDING_REJECTED,
                f"GAAG contract '{binding}' rejected this execution: {result.message}",
                result.to_dict(),
            )
