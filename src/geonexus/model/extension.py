"""``model`` profile for GeoMCP nodes: ``geo.invoke`` on ``type: model`` cards.

Built-in :class:`~geonexus.geomcp.extensions.GeoMCPExtension` (docs/LAYERING.md).
Configure with ``server.configure_extension("model", backend=ModelBackend(...))``.
"""

from __future__ import annotations

from typing import Any

from geonexus_core.geomcp.models import InvokeParams
from geonexus_core.geomcp.protocol import (
    GEOCARD_NOT_FOUND,
    INVALID_ARGUMENT,
    INVALID_PARAMS,
    GeoMCPProtocolError,
)

from ..geomcp.extensions import GeoMCPExtension


class ModelExtension(GeoMCPExtension):
    """``geo.invoke``: run a model GeoCard through its inference provider."""

    name = "model"
    options = ("backend",)
    backend: Any = None

    def enabled(self) -> bool:
        return self.backend is not None

    def methods(self) -> dict[str, Any]:
        return {"geo.invoke": self._handle_invoke}

    def _handle_invoke(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            invoke_params = InvokeParams(**params)
        except Exception as exc:
            raise GeoMCPProtocolError(INVALID_PARAMS, f"Invalid geo.invoke params: {exc}") from exc
        assert self.server is not None
        return self.server.invoke(invoke_params)

    def invocation_capability(self) -> dict[str, Any]:
        """``geo.invoke`` 的可用性声明。"""
        if self.backend is None:
            return {
                "enabled": False,
                "method": "geo.invoke",
                "reason": "此节点未配置 model_backend，geo.invoke 会返回 invalid_argument",
            }
        names = getattr(self.backend, "provider_names", None)
        return {
            "enabled": True,
            "method": "geo.invoke",
            "compute_gate": getattr(self.backend, "compute_gate", True),
            "providers": sorted(names() if callable(names) else (names or [])),
            "accepted_cards": ["model"],
        }

    def capability_details(self) -> dict[str, Any]:
        cap = self.invocation_capability()
        return {"providers": cap.get("providers", [])}

    def legacy_capabilities(self) -> dict[str, Any]:
        return {"model_invocation": self.invocation_capability()}

    def invoke(self, params: InvokeParams) -> dict[str, Any]:
        """Invoke a ``type: model`` GeoCard (unmetered; the server applies ``wrap``).

        Synchronous by design: the caller gets the full ModelOutcome --
        including ``error_code``, ``retryable`` and the compute-gate
        ``reasons`` -- as the JSON-RPC result.
        """
        if self.backend is None:
            raise GeoMCPProtocolError(
                INVALID_ARGUMENT,
                "此节点未配置模型调用能力（model_backend），无法执行 geo.invoke",
                {"capability": self.invocation_capability()},
            )
        assert self.server is not None
        card = self.server._resolve_card(params.model)
        if card is None:
            raise GeoMCPProtocolError(
                GEOCARD_NOT_FOUND,
                f"GeoCard not found: {params.model}",
                {"missing": params.model},
            )
        card_type = getattr(card, "type", None)
        card_type = getattr(card_type, "value", card_type)
        if card_type != "model":
            raise GeoMCPProtocolError(
                INVALID_ARGUMENT,
                f"geo.invoke 只接受 type=model 的卡片，{params.model} 是 {card_type!r}",
                {"model": params.model, "type": card_type},
            )

        timeout = params.timeout
        if timeout is None:
            timeout = float(getattr(card, "timeout_seconds", None) or 300.0)
        outcome = self.backend.invoke_card(
            card, params.inputs, params=params.params, timeout=timeout
        )
        return outcome.to_dict()
