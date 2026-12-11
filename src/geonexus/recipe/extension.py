"""``recipe`` profile for GeoMCP nodes: ``geo.plan`` and recipe discovery.

Built-in :class:`~geonexus.geomcp.extensions.GeoMCPExtension` (docs/LAYERING.md).
Configure with ``server.configure_extension("recipe", registry=...)``.
"""

from __future__ import annotations

import logging
from typing import Any

from geonexus_core.geomcp.models import DescribeParams, PlanParams
from geonexus_core.geomcp.protocol import (
    INVALID_PARAMS,
    RECIPE_NOT_FOUND,
    RECIPE_PARAM_INVALID,
    GeoMCPProtocolError,
)

from ..geomcp.extensions import GeoMCPExtension

logger = logging.getLogger(__name__)


class _RegistryRecipe:
    """本地目录没有、从注册中心取回的那条记录的最小外壳。

    ``geo.plan`` 只用到 ``.recipe``，所以不为了一个字段去重建 RecipeEntry
    （那会连带审核历史等本地概念一起造假）。
    """

    __slots__ = ("recipe",)

    def __init__(self, recipe: Any) -> None:
        self.recipe = recipe


def recipe_view(entry: Any) -> dict[str, Any]:
    """目录条目 → 线上视图（摘要 + 契约，不是整张配方；全文用 ``geo.plan``）。"""
    summary = getattr(entry, "summary", None)
    if callable(summary):
        return summary()
    recipe = getattr(entry, "recipe", None)
    if recipe is not None:
        return {
            "id": recipe.id,
            "name": recipe.name,
            "description": recipe.description,
            "version": recipe.version,
            "params": [p.name for p in recipe.params],
            "reusable_params": recipe.reusable_param_names(),
            "outputs": recipe.deliverable_names(),
        }
    return dict(entry) if isinstance(entry, dict) else {"recipe": str(entry)}


class RecipeExtension(GeoMCPExtension):
    """``geo.plan``: materialise an approved recipe into a run plan (read-only)."""

    name = "recipe"
    options = ("registry",)
    registry: Any = None

    def enabled(self) -> bool:
        return self.registry is not None

    def methods(self) -> dict[str, Any]:
        return {"geo.plan": self._handle_plan}

    def _handle_plan(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            plan_params = PlanParams(**params)
        except Exception as exc:
            raise GeoMCPProtocolError(INVALID_PARAMS, f"Invalid geo.plan params: {exc}") from exc
        return self.plan(plan_params)

    # -- capabilities / describe ------------------------------------------ #
    def entries(self) -> list[Any]:
        """目录里登记的配方（已批准优先）——没有目录就是空列表。"""
        registry = self.registry
        if registry is None:
            return []
        search = getattr(registry, "search", None)
        if callable(search):
            return list(search(approved_only=True))
        lister = getattr(registry, "list", None)
        return list(lister()) if callable(lister) else []

    def summaries(self) -> list[dict[str, Any]]:
        out = []
        for entry in self.entries():
            summary = getattr(entry, "summary", None)
            out.append(summary() if callable(summary) else getattr(entry, "recipe", entry))
        return out

    def planning_capability(self) -> dict[str, Any]:
        """``geo.plan`` 的可用性声明 —— 与 ``geo.invoke`` 同样的"先声明再调用"。"""
        if self.registry is None:
            return {
                "enabled": False,
                "method": "geo.plan",
                "reason": "此节点未绑定 recipe_registry，geo.plan 会返回 recipe_not_found",
            }
        return {
            "enabled": True,
            "method": "geo.plan",
            "read_only": True,
            "recipes": len(self.entries()),
        }

    def capability_details(self) -> dict[str, Any]:
        return {"recipes": len(self.entries())}

    def legacy_capabilities(self) -> dict[str, Any]:
        return {"recipes": self.summaries(), "recipe_planning": self.planning_capability()}

    def describe(self, params: DescribeParams, out: dict[str, Any]) -> None:
        recipes = self.entries()
        if params.recipes is not None:
            selected: list[Any] = []
            missing = []
            for address in params.recipes:
                found = self.find(address)
                if found is None:
                    missing.append(address)
                else:
                    selected.append(found)
            if missing:
                raise GeoMCPProtocolError(
                    RECIPE_NOT_FOUND,
                    f"Recipe(s) not found: {missing}",
                    {"missing": missing},
                )
            recipes = selected
        out["recipes"] = [recipe_view(e) for e in recipes]

    # -- resolution ------------------------------------------------------- #
    def find(self, address: str) -> Any | None:
        """把一个（可能没写版本的）地址解析成一条登记记录。

        1. 本地目录若被别的进程改过，先重载；
        2. 本地命中就直接用；
        3. 本地没有、但节点绑定了注册中心 —— 去注册中心问一次（共享目录才是权威）。
        """
        registry = self.registry
        if registry is not None:
            reloader = getattr(registry, "reload_if_changed", None)
            if callable(reloader):
                try:
                    reloader()
                except Exception:  # noqa: BLE001 - 目录坏了不该让物化变成 500
                    logger.warning("Recipe catalogue reload failed", exc_info=True)
            resolve = getattr(registry, "resolve", None)
            if callable(resolve):
                found = resolve(address, approved_only=True)
            else:
                # 兼容只实现 get 的目录：**自己**把审批状态也检查一遍，不能退回
                # 不带审批条件的 get —— 那等于让未过审的方案悄悄变得可运行。
                get = getattr(registry, "get", None)
                found = get(address) if callable(get) else None
                status = getattr(found, "status", None)
                if found is not None and status is not None and status != "approved":
                    found = None
            if found is not None:
                return found
        return self._from_registry(address)

    def _from_registry(self, address: str) -> Any | None:
        """向绑定的注册中心查一条已批准的方案（本地没有时）。"""
        registry_url = self.server.registry_url if self.server is not None else None
        if not registry_url:
            return None
        try:
            import httpx

            from . import Recipe

            url = f"{registry_url.rstrip('/')}/recipes/{address}"
            response = httpx.get(url, params={"approved_only": "true"}, timeout=5.0)
            if response.status_code != 200:
                return None
            payload = response.json()
            raw = ((payload or {}).get("entry") or {}).get("recipe")
            if not isinstance(raw, dict):
                return None
            return _RegistryRecipe(Recipe.from_dict(raw))
        except Exception:  # noqa: BLE001 - 注册中心不可达 = 本地也没有
            logger.debug("Recipe lookup at %s failed for %s", registry_url, address, exc_info=True)
            return None

    # -- geo.plan --------------------------------------------------------- #
    def plan(self, params: PlanParams) -> dict[str, Any]:
        """Materialise a recipe into a run (``geo.plan``) —— **只读**，不执行任何步骤。"""
        if self.registry is None:
            raise GeoMCPProtocolError(
                RECIPE_NOT_FOUND,
                "此节点未绑定 recipe_registry，无法物化配方",
                {"reason": "recipe_registry_not_configured"},
            )
        entry = self.find(params.recipe)
        if entry is None:
            raise GeoMCPProtocolError(
                RECIPE_NOT_FOUND,
                f"Recipe not found or not approved: {params.recipe}",
                {"recipe": params.recipe},
            )
        recipe = getattr(entry, "recipe", entry)

        from .materialize import deliverables as _deliverables
        from .materialize import materialize
        from .model import RecipeParamError

        resolver = self._resolve_plan_asset if params.resolve else None
        try:
            run = materialize(recipe, params.params, run_id=params.run_id, resolve=resolver)
        except RecipeParamError as exc:
            # 参数契约失败是**调用方**的错误，必须能被机器读懂（field/code）。
            raise GeoMCPProtocolError(RECIPE_PARAM_INVALID, str(exc), exc.to_dict()) from exc

        tasks = []
        for task_id in run.task_ids():
            task = run.graph.task(task_id)
            tasks.append(
                {
                    "task_id": task_id,
                    "step": task.labels.get("recipe_step"),
                    "kind": task.kind.value,
                    "uses": task.spec.get("uses"),
                    "declared_uses": task.spec.get("declared_uses"),
                    "depends_on": list(task.depends_on),
                    "params": task.spec.get("params", {}),
                    "inputs": {name: io.ref for name, io in task.inputs.items()},
                    "outputs": {name: io.ref for name, io in task.outputs.items()},
                }
            )

        return {
            "recipe": recipe.to_dict(),
            "recipe_id": recipe.id,
            "run_id": run.run_id,
            "params": run.params,
            "reusable_params": recipe.reusable_param_names(),
            "fixed_params": recipe.fixed_param_names(),
            "tasks": tasks,
            "deliverables": _deliverables(run),
        }

    def _resolve_plan_asset(self, uses: str) -> str:
        """把步骤声明的 ``uses`` 解析成实际引用；解析不到就保留原样（计划 ≠ 库存）。"""
        card = self.server._resolve_card(uses) if self.server is not None else None
        if card is None:
            return uses
        access = getattr(card, "access", None)
        endpoint = getattr(access, "endpoint", None) if access is not None else None
        return endpoint or uses
