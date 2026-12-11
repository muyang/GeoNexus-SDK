"""``pushdown`` and ``federation`` profiles for GeoMCP nodes.

Built-in :class:`~geonexus.geomcp.extensions.GeoMCPExtension` implementations
(docs/LAYERING.md):

- :class:`PushdownExtension` delegates ``geo.execute`` to the node that owns
  the data, resolved through a shared registry (``registry_url``), and makes
  the explainable local-vs-push decision for ``pushdown_spec``.
- :class:`FederationExtension` resolves ``federated_sources``
  (``<registry_url>#<card_id>``) one hop across registries.
"""

from __future__ import annotations

import logging
from typing import Any

from geonexus_core.geocard.model import GeoCard
from geonexus_core.geomcp.models import ExecuteParams
from geonexus_core.geomcp.protocol import (
    AUTHORIZATION_REQUIRED,
    EXECUTION_FAILED,
    FEDERATION_UNRESOLVED,
    GEOCARD_NOT_FOUND,
    INVALID_ARGUMENT,
    PUSHDOWN_UNRESOLVED,
    GeoMCPProtocolError,
)

from ..geomcp.extensions import ExecutionState, GeoMCPExtension
from ..geomcp.server import DELEGATE_MARKER

logger = logging.getLogger(__name__)


class PushdownExtension(GeoMCPExtension):
    """Move computation to the data: one-hop delegation to the owning node."""

    name = "pushdown"
    options = ("registry_url", "forward_api_key", "forward_timeout", "defaults")
    registry_url: str | None = None
    forward_api_key: str | None = None

    def __init__(self, **options: Any) -> None:
        self.forward_timeout = 60.0
        self.defaults: dict[str, Any] = {}
        super().__init__(**options)

    def configure(self, **options: Any) -> None:
        if "defaults" in options:
            options["defaults"] = dict(options["defaults"] or {})
        if "forward_timeout" in options and options["forward_timeout"] is None:
            options["forward_timeout"] = 60.0
        super().configure(**options)

    def enabled(self) -> bool:
        return bool(self.registry_url)

    def capability_details(self) -> dict[str, Any]:
        return {"registry_bound": bool(self.registry_url)}

    # -- hooks ------------------------------------------------------------ #
    def route(self, params: ExecuteParams) -> dict[str, Any] | None:
        """Unknown cards + registry bound + not already delegated → owner."""
        if not (params.geocards and self.registry_url) or params.params.get(DELEGATE_MARKER):
            return None
        assert self.server is not None
        unknown = [c for c in params.geocards if self.server._resolve_card(c) is None]
        if not unknown:
            return None
        logger.info(
            "Delegating geo.execute (cards %s) to owning node via %s", unknown, self.registry_url
        )
        return self.delegate(params, unknown)

    def admit(self, params: ExecuteParams, state: ExecutionState) -> dict[str, Any] | None:
        if not params.pushdown_spec:
            return None
        decision = self.decide(params)
        state.annotations["pushdown"] = decision
        if decision["decision"] != "push":
            return None
        delegated, owner_url = self.delegate_to_owner(
            params, state.cards, known_owners=state.owners
        )
        decision["owner"] = owner_url
        return delegated

    # -- decision --------------------------------------------------------- #
    def decide(self, params: ExecuteParams) -> dict[str, Any]:
        """local（数据拉来本节点算）vs push（推到数据属主节点算）的成本决策。

        估算全部显式：请求的 pushdown_spec 覆盖节点缺省，缺省覆盖内置保守值；
        **估不出来就老实回退 local 并写理由**，不编数字做决策。
        """
        spec = dict(params.pushdown_spec or {})
        strategy = str(spec.get("strategy", "auto")).lower()
        if strategy == "migrate":  # 方案文档用词：migrate = 数据迁来算
            strategy = "local"
        if strategy not in ("local", "push", "auto"):
            raise GeoMCPProtocolError(
                INVALID_ARGUMENT,
                f"pushdown_spec.strategy 只认 local|migrate|push|auto，收到 {strategy!r}",
                {"field": "pushdown_spec.strategy"},
            )
        est = {
            **self.defaults,
            **{k: v for k, v in spec.items() if k != "strategy" and v is not None},
        }
        data_bytes = est.get("data_bytes")
        bandwidth = est.get("bandwidth_bps")
        remote_queue = est.get("remote_queue_s")
        reasons: list[str] = []

        pull_s = push_s = None
        if data_bytes is not None and bandwidth:
            pull_s = round(float(data_bytes) / float(bandwidth), 3)
        if remote_queue is not None:
            push_s = round(float(remote_queue), 3)

        if strategy == "local":
            decision, why = "local", "strategy=local（调用方指定，数据迁移成本自担）"
        elif strategy == "push":
            decision, why = "push", "strategy=push（调用方指定）"
        else:  # auto
            if pull_s is None or push_s is None:
                decision = "local"
                why = (
                    "auto 回退 local：估算不全（缺 data_bytes/bandwidth_bps/"
                    "remote_queue_s 之一），不做无依据的决策"
                )
                reasons.append("missing-estimates")
            elif push_s < pull_s:
                decision, why = "push", f"auto：push 估算 {push_s}s < 拉数据 {pull_s}s"
            else:
                decision, why = "local", f"auto：拉数据 {pull_s}s ≤ push 估算 {push_s}s"
        return {
            "requested": str(spec.get("strategy", "auto")),
            "decision": decision,
            "owner": None,  # delegate_to_owner 解析后回填
            "estimates": {
                "pull_data_s": pull_s,
                "push_exec_s": push_s,
                "data_bytes": data_bytes,
                "bandwidth_bps": bandwidth,
                "remote_queue_s": remote_queue,
            },
            "reasons": reasons + [why],
        }

    # -- delegation ------------------------------------------------------- #
    def delegate_to_owner(
        self,
        params: ExecuteParams,
        resolved_cards: list[GeoCard],
        known_owners: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], str]:
        """push 决策落地：解析属主节点并委托（复用一跳委托语义）。"""
        if not self.registry_url:
            raise GeoMCPProtocolError(
                PUSHDOWN_UNRESOLVED,
                "pushdown 决策为 push，但本节点未绑定 registry，无法解析数据属主",
                {"reason": "no_registry_binding"},
            )
        owners: dict[str, str] = dict(known_owners or {})
        from ..registry import RegistryClient, RegistryClientError

        try:
            with RegistryClient(self.registry_url) as registry:
                for card in resolved_cards:
                    try:
                        entry = registry.get(card.id)
                    except RegistryClientError as miss:
                        if miss.code == 404:
                            continue  # 查无此卡 → 走 owner_unknown，不是查询故障
                        raise
                    if isinstance(entry, dict) and entry.get("node_url"):
                        owners[card.id] = entry["node_url"]
        except RegistryClientError as exc:
            raise GeoMCPProtocolError(
                PUSHDOWN_UNRESOLVED,
                f"pushdown 属主解析失败：registry 查询出错：{exc}",
                {"reason": "registry_lookup_failed"},
            ) from exc
        missing = [c.id for c in resolved_cards if c.id not in owners]
        if missing:
            raise GeoMCPProtocolError(
                PUSHDOWN_UNRESOLVED,
                f"pushdown 决策为 push，但以下 GeoCard 的属主解析不到：{missing}",
                {"reason": "owner_unknown", "cards": missing},
            )
        target = sorted(set(owners.values()))
        if len(target) > 1:
            raise GeoMCPProtocolError(
                PUSHDOWN_UNRESOLVED,
                f"pushdown 暂不支持多属主拆分执行：{target}",
                {"reason": "multi_owner", "owners": target},
            )
        assert self.server is not None
        unknown = [c.id for c in resolved_cards if self.server._resolve_card(c.id) is None]
        return (
            self.delegate(
                params, unknown or [c.id for c in resolved_cards], extra_owners=known_owners
            ),
            target[0],
        )

    def delegate(
        self, params: ExecuteParams, unknown: list[str], extra_owners: dict[str, str] | None = None
    ) -> dict[str, Any]:
        """Forward a request to the node that owns the first unknown card.

        One-hop semantics: the forwarded request carries the delegation
        marker, so the owner never re-delegates. The owner's result is
        relayed unchanged.
        """
        from ..registry import RegistryClient, RegistryClientError

        registry_url = self.registry_url
        assert registry_url is not None  # delegation is only entered when bound
        owners: dict[str, str] = dict(extra_owners or {})
        to_lookup = [c for c in unknown if c not in owners]
        try:
            with RegistryClient(registry_url) as registry:
                for card_id in to_lookup:
                    entry = registry.get(card_id)
                    if isinstance(entry, dict) and entry.get("node_url"):
                        owners[card_id] = entry["node_url"]
        except RegistryClientError as exc:
            raise GeoMCPProtocolError(
                EXECUTION_FAILED,
                f"Delegation failed: registry lookup error: {exc}",
            ) from exc
        missing = [c for c in unknown if c not in owners]
        if missing:
            raise GeoMCPProtocolError(
                GEOCARD_NOT_FOUND,
                f"GeoCard(s) not found at registry {registry_url}: {missing}",
                {"missing": missing},
            )
        owner = owners[unknown[0]]
        forward_params = dict(params.params)
        forward_params[DELEGATE_MARKER] = True
        try:
            from geonexus_core.geomcp.client import GeoMCPClient, GeoMCPClientError

            # Present this node's outbound credential to the owner so the
            # delegated execution authenticates (per-node key model).
            forward_key = self.forward_api_key
            governance = self.server.governance if self.server is not None else None
            if governance is not None:
                from ..operations.identity import CURRENT

                context = CURRENT.get()
                if context is None or governance.credentials is None:
                    raise GeoMCPProtocolError(
                        AUTHORIZATION_REQUIRED, "Tenant-scoped delegation credential required"
                    )
                forward_key = governance.credentials(context, unknown[0], "delegate:" + owner)
            with GeoMCPClient(owner, timeout=self.forward_timeout, api_key=forward_key) as client:
                return client.execute(
                    skill=params.skill,
                    geocards=params.geocards,
                    spatial=(
                        params.spatial.model_dump(exclude_none=True) if params.spatial else None
                    ),
                    temporal=(
                        params.temporal.model_dump(exclude_none=True) if params.temporal else None
                    ),
                    params=forward_params,
                    request_id=params.request_id,
                )
        except GeoMCPClientError as exc:
            raise GeoMCPProtocolError(
                EXECUTION_FAILED,
                f"Delegation to {owner} failed: {exc}",
                {"owner": owner, "code": exc.code},
            ) from exc


class FederationExtension(GeoMCPExtension):
    """Resolve ``federated_sources`` one hop across registries (approved only)."""

    name = "federation"

    def resolve(self, params: ExecuteParams, state: ExecutionState) -> None:
        if not params.federated_sources:
            return
        meta: list[dict[str, Any]] = []
        known = {c.id for c in state.cards}
        for src in dict.fromkeys(params.federated_sources):  # 去重且保序
            card, owner, reg_url = self.resolve_source(src)
            if card.id not in known:
                state.cards.append(card)
                known.add(card.id)
            meta.append({"source": src, "card": card.id, "owner": owner, "registry": reg_url})
            state.owners[card.id] = owner
        if meta:
            # 联邦溯源：这张卡从哪个注册中心、谁的节点解析来的，本地/委托结果都必须留痕
            state.annotations["federated"] = meta

    def resolve_source(self, source: str) -> tuple[GeoCard, str, str]:
        """解析一条跨注册中心引用：``<registry_url>#<card_id>``。

        一跳、只认 approved；解析失败一律 2009 —— 联邦引用是调用方的显式声明，
        静默忽略等于偷偷换语义。
        """
        from ..registry import RegistryClient, RegistryClientError

        reg_url, sep, card_id = source.rpartition("#")
        if not sep or not reg_url.startswith(("http://", "https://")) or not card_id:
            raise GeoMCPProtocolError(
                FEDERATION_UNRESOLVED,
                f"federated source 格式应为 <registry_url>#<card_id>：{source!r}",
                {"reason": "malformed_source", "source": source},
            )
        try:
            with RegistryClient(reg_url) as remote:
                entry = remote.get(card_id)
        except RegistryClientError as exc:
            reason = "card_not_found" if exc.code == 404 else "registry_unreachable"
            raise GeoMCPProtocolError(
                FEDERATION_UNRESOLVED,
                f"联邦解析失败（{reason}）：{source}（{exc}）",
                {"reason": reason, "source": source},
            ) from exc
        if not isinstance(entry, dict) or entry.get("status") != "approved":
            raise GeoMCPProtocolError(
                FEDERATION_UNRESOLVED,
                f"联邦条目未批准，拒绝引用：{source}",
                {
                    "reason": "not_approved",
                    "source": source,
                    "status": entry.get("status") if isinstance(entry, dict) else None,
                },
            )
        try:
            card = GeoCard.model_validate(entry["card"])
        except Exception as exc:
            raise GeoMCPProtocolError(
                FEDERATION_UNRESOLVED,
                f"联邦卡片 schema 校验失败：{source}（{exc}）",
                {"reason": "bad_card", "source": source},
            ) from None
        return card, str(entry.get("node_url") or ""), reg_url
