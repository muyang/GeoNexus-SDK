"""GeoNexus command line interface.

Commands::

    geonexus version
    geonexus card validate FILE
    geonexus card inspect FILE
    geonexus node start [--host H] [--port P] [--name N] [--bare]
    geonexus skill list [--url URL]
    geonexus demo amazon-ndvi [--output DIR] [--port N] [--no-server]
    geonexus init PROJECT
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from . import __version__

logger = logging.getLogger("geonexus.cli")


def _find_examples_dir() -> Path | None:
    """Locate the bundled examples directory.

    Priority: ``GEONEXUS_EXAMPLES_DIR`` env var > repo layout relative to the
    installed package > current working directory.
    """
    import os

    env = os.environ.get("GEONEXUS_EXAMPLES_DIR")
    if env:
        candidate = Path(env)
        if (candidate / "amazon_ndvi" / "geocard.yaml").exists():
            return candidate
    pkg = Path(__file__).resolve()
    candidate = pkg.parent.parent.parent / "examples"
    if (candidate / "amazon_ndvi" / "geocard.yaml").exists():
        return candidate
    candidate = Path.cwd() / "examples"
    if (candidate / "amazon_ndvi" / "geocard.yaml").exists():
        return candidate
    return None


def _load_demo_module() -> Any:
    """Import ``examples.case_studies.legacy.amazon_ndvi.skill`` so the CLI can run the demo."""
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        return None
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.amazon_ndvi.skill as demo_skill  # noqa: PLC0415

    return demo_skill


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_version(args: argparse.Namespace) -> int:
    print(f"geonexus {__version__}")
    return 0


def cmd_card_validate(args: argparse.Namespace) -> int:
    from .geocard import GeoCardError, GeoCardValidationError, load_geocard

    try:
        card = load_geocard(args.file, validate=True)
    except GeoCardValidationError as exc:
        print(f"INVALID: {args.file}")
        for error in exc.errors:
            print(f"  - {error}")
        return 1
    except GeoCardError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {args.file}")
    print(f"  id:          {card.id}")
    print(f"  type:        {card.type}")
    print(f"  name:        {card.name}")
    print(f"  version:     {card.geocard_version}")
    print(f"  capabilities: {', '.join(card.capability_names()) or '-'}")
    print(f"  bands:       {', '.join(card.band_names()) or '-'}")
    return 0


def cmd_card_inspect(args: argparse.Namespace) -> int:
    from .geocard import GeoCardError, load_geocard_dict

    try:
        data = load_geocard_dict(args.file, validate=False)
    except GeoCardError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    import json

    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


def _register_demo_assets(node: Any, out: Any = None) -> None:
    """Register the bundled demo GeoCard and ndvi-analysis skill on a node.

    ``out`` selects where progress messages go (default: stdout). MCP stdio
    bridges must pass ``sys.stderr`` so the protocol stream stays clean.
    """
    out = out or sys.stdout
    demo = _load_demo_module()
    examples_dir = _find_examples_dir()
    if demo is None or examples_dir is None:
        print(
            "WARNING: examples directory not found; starting without demo assets "
            "(GEONEXUS_EXAMPLES_DIR can point to it).",
            file=sys.stderr,
        )
        return
    from .geocard import GeoCardBuilder, load_geocard
    from .geonode import Skill

    card = load_geocard(examples_dir / "amazon_ndvi" / "geocard.yaml")
    node.register_geocard(card)
    skill_card = (
        GeoCardBuilder(
            id="skill-ndvi-analysis",
            type="skill",
            name="NDVI Analysis Skill",
            description="Compute NDVI from red/NIR rasters (demo, synthetic data).",
        )
        .capability("ndvi")
        .build()
    )
    skill = Skill(
        name="ndvi-analysis",
        description="Compute NDVI from red/NIR rasters (demo skill, synthetic data).",
        input_schema={"required": ["red", "nir"]},
        output_schema={},
        handler=demo.ndvi_analysis_handler,
        geocard=skill_card,
    )
    node.register_skill_object(skill)
    print(
        f"Registered demo assets: GeoCard '{card.id}', skill 'ndvi-analysis' (synthetic data).",
        file=out,
    )


def _parse_param_assignments(pairs: list[str] | None) -> dict:
    """``--param year=2019`` → ``{"year": "2019"}``。

    值一律先按字符串收，JSON 形状（``[``/``{``）才尝试解析；真正的类型收敛交给
    配方的参数契约（``resolve_params``）—— 命令行不该自带第二套类型规则。
    """
    import json

    out: dict = {}
    for item in pairs or []:
        if "=" not in item:
            raise ValueError(f"expected NAME=VALUE, got {item!r}")
        name, _, raw = item.partition("=")
        name = name.strip()
        raw = raw.strip()
        if not name:
            raise ValueError(f"expected NAME=VALUE, got {item!r}")
        if raw[:1] in ("[", "{"):
            try:
                out[name] = json.loads(raw)
                continue
            except json.JSONDecodeError:
                pass
        out[name] = raw
    return out


def cmd_recipe_validate(args: argparse.Namespace) -> int:
    from .recipe import RecipeError, RecipeValidationError, load_recipe

    try:
        recipe = load_recipe(args.file)
    except RecipeValidationError as exc:
        print(f"INVALID: {args.file}")
        for error in exc.errors:
            print(f"  - {error}")
        return 1
    except RecipeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {args.file}")
    print(f"  id:          {recipe.id}")
    print(f"  name:        {recipe.name or '-'}")
    print(f"  version:     {recipe.recipe_version}")
    print(f"  steps:       {len(recipe.steps)} ({', '.join(s.id for s in recipe.steps)})")
    print(f"  entrypoint:  {recipe.entry()}")
    print(f"  reusable:    {', '.join(recipe.reusable_param_names()) or '-'}")
    print(f"  fixed:       {', '.join(recipe.fixed_param_names()) or '-'}")
    print(f"  outputs:     {', '.join(recipe.deliverable_names()) or '-'}")
    print(f"  uses:        {', '.join(recipe.uses()) or '-'}")
    return 0


def cmd_recipe_inspect(args: argparse.Namespace) -> int:
    import json

    from .recipe import RecipeError, load_recipe

    try:
        recipe = load_recipe(args.file)
    except RecipeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(recipe.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_recipe_plan(args: argparse.Namespace) -> int:
    """把配方 + 参数物化成一次运行，打印任务图 —— 复用前先看清楚会发生什么。"""
    import json

    from .recipe import RecipeError, RecipeParamError, load_recipe, materialize

    try:
        recipe = load_recipe(args.file)
        params = _parse_param_assignments(args.param)
        plan = materialize(recipe, params, run_id=args.run_id)
    except RecipeParamError as exc:
        print(f"PARAM ERROR: {exc}", file=sys.stderr)
        print(f"  field: {exc.field}  code: {exc.code}", file=sys.stderr)
        return 2
    except (RecipeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False))
        return 0

    print(f"recipe: {plan.recipe_id}")
    print(f"run:    {plan.run_id}")
    print("params:")
    for name, value in plan.params.items():
        print(f"  {name} = {value!r}")
    print("tasks:")
    for task_id in plan.task_ids():
        task = plan.graph.task(task_id)
        deps = ", ".join(task.depends_on) or "-"
        print(f"  {task_id}  [{task.kind.value}] {task.spec['uses']}")
        print(f"      depends_on: {deps}")
        if task.spec.get("params"):
            print(f"      params:     {task.spec['params']}")
    print("deliverables:")
    for name, ref in plan.output_refs().items():
        print(f"  {name}: {ref}")
    return 0


def _recipe_target(args: argparse.Namespace) -> str:
    """``--catalogue PATH`` 还是 ``--url URL``：一次只能用一种，且必须给一个。

    两种模式不是重复：文件模式适合单机/离线（也是 ``node start --recipes`` 的来源），
    HTTP 模式才连得上**已经在跑**的注册中心 —— 否则本地写文件、服务端读内存，
    两边各自以为自己是目录，谁也看不见谁。
    """
    catalogue = getattr(args, "catalogue", None)
    url = getattr(args, "url", None)
    if catalogue and url:
        raise ValueError("--catalogue 与 --url 只能给一个")
    if catalogue:
        return "file"
    if url:
        return "http"
    raise ValueError("需要 --catalogue PATH（本地目录）或 --url URL（运行中的注册中心）")


def cmd_recipe_register(args: argparse.Namespace) -> int:
    from .recipe import RecipeConflict, RecipeError, RecipeRegistry, load_recipe
    from .registry import RegistryClient, RegistryClientError

    try:
        mode = _recipe_target(args)
        recipe = load_recipe(args.file)
        if mode == "http":
            with RegistryClient(args.url, api_key=args.api_key) as client:
                result = client.register_recipe(
                    recipe.to_dict(),
                    node_url=args.provider or "cli",
                    status=args.status,
                    submitted_by=args.by,
                    replace=args.replace,
                )
            entry_id = result.get("id", recipe.id)
            entry_status = (result.get("entry") or {}).get("status", args.status)
            target = args.url
        else:
            registry = RecipeRegistry(args.catalogue)
            entry = registry.register(
                recipe,
                provider_url=args.provider or "",
                status=args.status,
                submitted_by=args.by,
                replace=args.replace,
            )
            entry_id, entry_status, target = entry.recipe_id, entry.status, args.catalogue
    except RecipeConflict as exc:
        print(f"CONFLICT: {exc}", file=sys.stderr)
        return 1
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (RecipeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"REGISTERED: {entry_id}  status={entry_status}")
    print(f"  target: {target}")
    if entry_status != "approved":
        print("  note: not approved yet — `recipe search --approved-only` will not show it")
    return 0


def cmd_recipe_search(args: argparse.Namespace) -> int:
    import json

    from .recipe import RecipeRegistry
    from .registry import RegistryClient, RegistryClientError

    try:
        mode = _recipe_target(args)
        if mode == "http":
            with RegistryClient(args.url, api_key=args.api_key) as client:
                hits = client.list_recipes(
                    status=None if args.approved_only else getattr(args, "status", None),
                    query=args.query or None,
                    namespace=args.namespace,
                    tag=args.tag,
                    param=args.param,
                    role=args.output_role,
                    approved_only=args.approved_only,
                )
        else:
            registry = RecipeRegistry(args.catalogue)
            hits = [
                h.summary()
                for h in registry.search(
                    args.query or "",
                    namespace=args.namespace,
                    tag=args.tag,
                    param=args.param,
                    output_role=args.output_role,
                    approved_only=args.approved_only,
                    limit=args.limit,
                )
            ]
    except (RegistryClientError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.limit:
        hits = hits[: args.limit]
    if args.json:
        print(json.dumps(hits, indent=2, ensure_ascii=False))
        return 0
    if not hits:
        print("no recipes matched")
        return 0
    for summary in hits:
        print(f"{summary['id']}  [{summary['status']}]")
        print(f"    {summary['name']}")
        print(
            f"    steps={summary['steps']}  "
            f"reusable={', '.join(summary.get('reusable_params') or []) or '-'}"
        )
        print(f"    outputs={', '.join(summary.get('outputs') or []) or '-'}")
    return 0


def cmd_recipe_fork(args: argparse.Namespace) -> int:
    """派生一份配方 —— "复用"这个词的可执行形式。"""
    from .recipe import Recipe, RecipeError, RecipeNotFound, RecipeRegistry, save_recipe
    from .registry import RegistryClient, RegistryClientError

    try:
        mode = _recipe_target(args)
        params = _parse_param_assignments(args.set)
        fixed = _parse_param_assignments(args.fix)
        if mode == "http":
            with RegistryClient(args.url, api_key=args.api_key) as client:
                result = client.fork_recipe(
                    args.address,
                    namespace=args.namespace,
                    name=args.name,
                    version=args.version,
                    params=params or None,
                    fixed=fixed or None,
                    title=args.title,
                    register=not args.no_register,
                )
            forked = Recipe.from_dict(result["recipe"])
        else:
            registry = RecipeRegistry(args.catalogue)
            forked = registry.fork(
                args.address,
                namespace=args.namespace,
                name=args.name,
                version=args.version,
                params=params,
                fixed=fixed,
                title=args.title,
                register=not args.no_register,
                approved_only=not args.allow_unapproved,
            )
    except RecipeNotFound as exc:
        print(f"NOT FOUND: {exc}", file=sys.stderr)
        return 1
    except RecipeError as exc:
        print(f"NOT FOUND: {exc}", file=sys.stderr)
        return 1
    except (RegistryClientError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"FORKED: {args.address} → {forked.id}")
    if not args.no_register:
        print("  registered as pending; run `recipe search` to confirm")
    if args.output:
        save_recipe(forked, args.output)
        print(f"  written: {args.output}")
    else:
        print(forked.to_yaml())
    return 0


def cmd_market(args: argparse.Namespace) -> int:
    """公共产品市场：publish / search / install / uninstall。"""
    import json as _json

    from .market import MarketError, install_plugin, sha256_file, uninstall_plugin
    from .registry import RegistryClient

    reg = args.registry_url
    cmd = args.market_command
    try:
        with RegistryClient(reg, api_key=args.api_key) as client:
            if cmd == "publish":
                digest = sha256_file(args.file) if args.file else None
                plugin = {
                    "name": args.name,
                    "version": args.version,
                    "plane": args.plane,
                    "install_ref": args.install_ref,
                    "sha256": digest,
                    "description": args.description or "",
                    "tags": [t for t in (args.tags or "").split(",") if t],
                }
                out = client.publish_plugin(plugin)
                entry = out.get("entry", {})
                if args.json:
                    print(_json.dumps(out, ensure_ascii=False, indent=2))
                else:
                    print(
                        f"已发布 {entry.get('name')}@{entry.get('version')} "
                        f"（status={entry.get('status')}，待审；approve 后才可安装）"
                    )
                    if digest:
                        print(f"  sha256: {digest}")
                return 0
            if cmd == "search":
                status = None if args.status == "all" else args.status
                items = client.list_plugins(status=status, q=args.query or "")
                if args.json:
                    print(_json.dumps(items, ensure_ascii=False, indent=2))
                else:
                    if not items:
                        print("（没有匹配的条目）")
                    for e in items:
                        print(
                            f"  {e['name']}@{e['version']}  [{e['status']}]  "
                            f"{e.get('plane')}  {e.get('description', '')[:60]}"
                        )
                        print(f"      ref={e['install_ref']}  sha256={e.get('sha256') or '-'}")
                return 0
            if cmd == "install":
                name, _, version = args.package.partition("@")
                if version:
                    entry = client.get_plugin(name, version)
                else:
                    approved = [
                        e for e in client.list_plugins(status="approved") if e["name"] == name
                    ]
                    if not approved:
                        print(f"市场里没有已批准的 {name}（search --status all 看看是否在审）")
                        return 1
                    entry = approved[-1]
                out = install_plugin(entry, target=args.target)
                if args.json:
                    print(_json.dumps(out, ensure_ascii=False, indent=2))
                else:
                    print(f"已安装 {out['installed']} → {out['target']}")
                    print(
                        f"  sha256 校验：{out['sha256_verified'] or '无（pip 引荐，无法预验证）'}"
                    )
                    print("  重启节点后生效（entry-points 在启动时发现）")
                return 0
            if cmd == "uninstall":
                out = uninstall_plugin(args.package, target=args.target)
                print(
                    _json.dumps(out, ensure_ascii=False)
                    if args.json
                    else f"已卸载 {out['uninstalled']}（{out['target']}）"
                    + (f" 移除：{out.get('removed')}" if out.get("removed") else "")
                )
                return 0
        return 1
    except MarketError as exc:
        print(f"市场操作失败：{exc}")
        return 1


def cmd_register(args: argparse.Namespace) -> int:
    """轻量登记向导：探测 → 建卡 → 校验 → 提交（默认 dry-run，绝不默认发布）。"""
    import json as _json

    from .register import build_card, probe_target, submit, validate_card

    probe = probe_target(args.target)
    overrides: dict[str, str] = {}
    for kv in args.set or []:
        key, _, val = kv.partition("=")
        overrides[key.strip()] = val.strip()
    if args.interactive:
        print(f"探测结果：{probe.kind}  @ {probe.target}")
        for w in probe.warnings:
            print(f"  ! {w}")
        for key, label, hint in (
            ("name", "名称", probe.facts.get("title") or ""),
            ("license", "许可（如 CC-BY-4.0 / proprietary）", ""),
            ("sensitivity", "敏感度 public/internal/restricted", "public"),
            ("provider", "提供方", ""),
        ):
            if key in overrides:
                continue
            ans = input(f"  {label}{' [' + hint + ']' if hint else ''}: ").strip()
            if ans:
                overrides[key] = ans
            elif hint:
                overrides[key] = hint
    card, warnings = build_card(probe, overrides)
    problems = validate_card(card)
    payload = {"probe": probe.as_dict(), "card": card, "warnings": warnings, "problems": problems}
    if args.json:
        pass  # 单一 JSON 文档：submit 结果稍后并进同一次输出（BFF 要能 parse）
    else:
        print(f"类型：{probe.kind} → GeoCard type={card['type']}")
        print(f"卡片：{card['id']}  ·  {card['name']}")
        if card.get("spatial"):
            print(f"范围：{card['spatial']['bbox']}（{card['spatial']['crs']}）")
        else:
            print("范围：无（非空间资产，走侧栏）")
        for w in warnings:
            print(f"  ! {w}")
        for pr in problems:
            print(f"  ✗ 校验：{pr}")
    if problems:
        return 1
    result = submit(
        card,
        to=args.to,
        registry_url=args.registry_url,
        platform_url=args.platform_url,
        token=args.token,
        login=tuple(args.login.split(":", 1)) if args.login else None,
        status=args.status,
        node_url=args.node_url,
    )
    if not args.json:
        if result.get("submitted"):
            print(f"已提交到 {result['to']}（status={args.status}）：{result.get('card_id')}")
        elif args.to == "dry":
            print("dry-run：未提交。加 --to registry / --to platform 才会真的登记。")
        else:
            print(f"提交失败：{result}")
    else:
        payload["submit"] = result
        print(_json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if (result.get("submitted") or args.to == "dry") else 1


def _node_api_keys(args: argparse.Namespace) -> set[str]:
    """Node write keys from ``--api-key`` (repeatable) and ``GEONEXUS_NODE_API_KEYS``."""
    keys = {k for k in (getattr(args, "api_key", None) or []) if k}
    env = os.environ.get("GEONEXUS_NODE_API_KEYS", "")
    keys.update(k.strip() for k in env.split(",") if k.strip())
    return keys


def _add_node_auth_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--api-key",
        action="append",
        default=None,
        metavar="KEY",
        help="X-API-Key required for writes (repeatable; also GEONEXUS_NODE_API_KEYS=k1,k2)",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Allow a non-loopback --host WITHOUT write authentication "
        "(trusted network / authenticating proxy only)",
    )


def _refuse_insecure_bind(node: Any, host: str) -> int | None:
    from .geomcp.security import InsecureBindError

    try:
        node.check_bind(host)
    except InsecureBindError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return None


def cmd_node_start(args: argparse.Namespace) -> int:
    from .geonode import GeoNode

    recipe_registry = None
    gaag_registry = None
    if args.gaag_db:
        from .gaag import GAAGRegistry

        gaag_registry = GAAGRegistry(persist_path=args.gaag_db)
        print(f"  GAAG registry from {args.gaag_db}; geo.execute contract_binding enabled")
    if getattr(args, "recipes", None):
        from .recipe import RecipeRegistry

        recipe_registry = RecipeRegistry(args.recipes)
        print(f"Loaded {len(recipe_registry)} recipe(s) from {args.recipes}; geo.plan enabled")
    node = GeoNode(
        name=args.name,
        host=args.host,
        port=args.port,
        recipe_registry=recipe_registry,
        gaag_registry=gaag_registry,
        api_keys=_node_api_keys(args),
        allow_insecure=args.insecure,
    )
    refused = _refuse_insecure_bind(node, args.host)
    if refused is not None:
        return refused
    if not args.bare:
        _register_demo_assets(node)
    for ogc_ref in args.ogc_process or []:
        api_url, _, process_id = ogc_ref.partition("::")
        if not api_url or not process_id:
            print(
                f"ERROR: --ogc-process must be 'URL::PROCESS_ID', got {ogc_ref!r}",
                file=sys.stderr,
            )
            return 1
        try:
            from .adapters import register_ogc_process_skill

            register_ogc_process_skill(node, api_url, process_id)
            print(f"Registered remote OGC process skill '{process_id}' -> {api_url}")
        except Exception as exc:  # noqa: BLE001 - startup reporting
            print(
                f"WARNING: could not register OGC process '{process_id}': {exc}",
                file=sys.stderr,
            )
    print(f"Starting GeoNode '{node.name}' on {args.host}:{args.port} ...")
    if args.registry:
        try:
            node.advertise(args.registry)
            node.set_registry(args.registry)
            print(
                f"Advertised cards and skills at registry {args.registry}; "
                "node-level delegation enabled"
            )
        except Exception as exc:  # noqa: BLE001 - startup reporting
            print(f"WARNING: could not advertise at {args.registry}: {exc}", file=sys.stderr)
    node.run()  # blocking
    return 0


def cmd_skill_list(args: argparse.Namespace) -> int:
    from .geomcp import GeoMCPClient, GeoMCPClientError

    try:
        with GeoMCPClient(args.url, timeout=args.timeout) as client:
            caps = client.capabilities()
    except GeoMCPClientError as exc:
        print(
            f"Could not reach a GeoNode at {args.url}: {exc}\nStart one with: geonexus node start",
            file=sys.stderr,
        )
        return 1
    skills = caps.get("skills", [])
    if not skills:
        print(f"No skills registered on {args.url}.")
        return 0
    print(f"Skills on {args.url} ({len(skills)}):")
    for skill in skills:
        print(f"  - {skill['name']}: {skill['description']}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples (amazon_ndvi). "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.amazon_ndvi.run_demo as demo

    demo.run(output_dir=args.output, port=args.port, use_server=not args.no_server)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    project_dir = Path(args.project)
    if project_dir.exists() and any(project_dir.iterdir()):
        print(f"ERROR: {project_dir} exists and is not empty.", file=sys.stderr)
        return 1
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "geocard.yaml").write_text(_INIT_GEOCARD_TEMPLATE, encoding="utf-8")
    (project_dir / "README.md").write_text(
        "# " + project_dir.name + "\n\nGeoNexus project scaffold. "
        "See docs/QUICKSTART.md for next steps.\n",
        encoding="utf-8",
    )
    print(f"Initialized GeoNexus project at {project_dir}")
    return 0


_INIT_GEOCARD_TEMPLATE = """\
geocard_version: "0.1"
id: my-first-asset
type: data
name: My First Asset
description: Describe your geospatial asset here.
spatial:
  bbox: [-74.0, -16.0, -44.0, 6.0]
  crs: "EPSG:4326"
  resolution: 10
temporal:
  start: "2020-01-01"
  end: "2030-12-31"
bands:
  - name: B04
    dtype: uint16
    units: dn
capabilities:
  - ndvi
"""


def cmd_card_import_stac(args: argparse.Namespace) -> int:
    from .adapters import StacAdapterError, import_stac_item

    try:
        card = import_stac_item(args.source, node_url=args.node, timeout=args.timeout)
    except StacAdapterError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Imported STAC item '{args.source}' as GeoCard '{card.id}'")
    print(f"  id:          {card.id}")
    print(f"  name:        {card.name}")
    print(
        f"  spatial:     {card.spatial.crs if card.spatial else '-'} "
        f"bbox={card.spatial.bbox if card.spatial else '-'}"
    )
    if card.temporal:
        print(f"  temporal:    {card.temporal.start} .. {card.temporal.end}")
    print(f"  bands:       {', '.join(card.band_names()) or '-'}")
    print(
        f"  access:      {card.access.protocol if card.access else '-'} "
        f"{card.access.endpoint if card.access else ''}"
    )
    if args.output:
        card.save(args.output)
        print(f"  saved to:    {args.output}")
    return 0


def _print_imported_card(card: Any, source: str, kind: str) -> None:
    print(f"Imported {kind} '{source}' as GeoCard '{card.id}'")
    print(f"  id:          {card.id}")
    print(f"  type:        {card.type}")
    print(f"  name:        {card.name}")
    print(
        f"  spatial:     {card.spatial.crs if card.spatial else '-'} "
        f"bbox={card.spatial.bbox if card.spatial else '-'}"
    )
    if card.temporal:
        print(f"  temporal:    {card.temporal.start} .. {card.temporal.end}")
    print(f"  inputs:      {[i.name for i in card.inputs] or '-'}")
    print(f"  outputs:     {[o.name for o in card.outputs] or '-'}")
    print(
        f"  access:      {card.access.protocol if card.access else '-'} "
        f"{card.access.endpoint if card.access else ''}"
    )


def cmd_card_import_ogc(args: argparse.Namespace) -> int:
    from .adapters import (
        OgcAdapterError,
        fetch_ogc_collection,
        fetch_ogc_feature,
    )

    if args.feature:
        if not args.collection:
            print("ERROR: --collection is required with --feature", file=sys.stderr)
            return 1
        try:
            card = fetch_ogc_feature(args.url, args.collection, args.feature, timeout=args.timeout)
        except OgcAdapterError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        _print_imported_card(card, f"{args.collection}/{args.feature}", "OGC feature")
    else:
        if not args.collection:
            print("ERROR: --collection is required (or pass --feature)", file=sys.stderr)
            return 1
        try:
            card = fetch_ogc_collection(args.url, args.collection, timeout=args.timeout)
        except OgcAdapterError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        _print_imported_card(card, args.collection, "OGC collection")
    if args.output:
        card.save(args.output)
        print(f"  saved to:    {args.output}")
    return 0


def cmd_card_import_ogc_process(args: argparse.Namespace) -> int:
    from .adapters import OgcAdapterError, fetch_ogc_process

    try:
        card = fetch_ogc_process(args.url, args.process, timeout=args.timeout)
    except OgcAdapterError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    _print_imported_card(card, args.process, "OGC process")
    if args.output:
        card.save(args.output)
        print(f"  saved to:    {args.output}")
    return 0


def cmd_registry_start(args: argparse.Namespace) -> int:
    from .registry import RegistryServer

    api_keys = {args.api_key} if args.api_key else set()
    peers = args.peer or []
    print(
        f"Starting GeoCard Registry on {args.host}:{args.port} "
        f"(persist={args.persist or '-'}, auth={'on' if api_keys else 'off'}, "
        f"peers={len(peers)}) ..."
    )
    server = RegistryServer(
        name=args.name,
        persist_path=args.persist,
        api_keys=api_keys,
        peers=peers,
        health_probe=args.health_probe,
        recipe_persist_path=getattr(args, "recipes", None),
    )
    for peer in peers:
        print(f"  peer: {peer}")
    if args.persist or getattr(args, "recipes", None):
        print(f"  recipes: {args.recipes or (args.persist + '.recipes.json')}")
        print("  ... point `node start --recipes <that file>` at it to enable geo.plan")
    server.run(host=args.host, port=args.port)
    return 0


def cmd_registry_sync(args: argparse.Namespace) -> int:
    from .registry import RegistryClient, RegistryClientError

    try:
        with RegistryClient(args.url, timeout=args.timeout, api_key=args.api_key) as registry:
            report = registry._call("POST", "/sync")
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Sync report from {args.url}:")
    print(f"  peers:            {report.get('peers')}")
    print(f"  cards_added:      {report.get('cards_added')}")
    print(f"  cards_updated:    {report.get('cards_updated')}")
    print(f"  cards_skipped:    {report.get('cards_skipped')}")
    print(f"  skills_added:     {report.get('skills_added')}")
    print(f"  skills_updated:   {report.get('skills_updated')}")
    print(f"  skills_skipped:   {report.get('skills_skipped')}")
    errors = report.get("errors") or {}
    for peer, err in errors.items():
        print(f"  error ({peer}): {err}")
    return 0


def cmd_registry_register(args: argparse.Namespace) -> int:
    from .geocard import GeoCardError, load_geocard
    from .registry import RegistryClient, RegistryClientError

    try:
        card = load_geocard(args.file)
    except GeoCardError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    try:
        with RegistryClient(args.url, api_key=args.api_key) as registry:
            result = registry.register(card, node_url=args.node)
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Registered '{card.id}' -> {args.node} at {args.url}")
    print(f"  entry: {result.get('entry')}")
    return 0


def cmd_registry_search(args: argparse.Namespace) -> int:
    from .registry import RegistryClient, RegistryClientError

    bbox = None
    if args.bbox:
        try:
            bbox = [float(x) for x in args.bbox.split(",")]
        except ValueError:
            print("ERROR: --bbox must be 'w,s,e,n'", file=sys.stderr)
            return 1
    results: list[dict[str, Any]] = []
    try:
        with RegistryClient(args.url, timeout=args.timeout) as registry:
            results = registry.search(
                capability=args.capability,
                type=args.type,
                bbox=bbox,
                crs=args.crs,
                start=args.start,
                end=args.end,
                required_bands=([b for b in args.bands.split(",") if b] if args.bands else None),
            )
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not results:
        print(f"No cards match on {args.url}.")
        return 0
    print(f"{len(results)} card(s) match on {args.url}:")
    for result in results:
        entry = result["entry"]
        card = entry["card"]
        print(f"  - {card['id']} ({card['type']}) -> {entry['node_url']}")
        contract = result.get("contract")
        if contract:
            print(f"      contract satisfied={contract['satisfied']}")
    return 0


def cmd_registry_skill_register(args: argparse.Namespace) -> int:
    from .registry import RegistryClient, RegistryClientError

    capabilities = [c for c in args.capability.split(",") if c] if args.capability else []
    try:
        with RegistryClient(args.url, timeout=args.timeout, api_key=args.api_key) as registry:
            registry.register_skill(
                name=args.name,
                node_url=args.node,
                description=args.description,
                capabilities=capabilities,
            )
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Registered skill '{args.name}' -> {args.node} at {args.url}")
    print(f"  capabilities: {capabilities or '-'}")
    return 0


def cmd_registry_skill_list(args: argparse.Namespace) -> int:
    from .registry import RegistryClient, RegistryClientError

    try:
        with RegistryClient(args.url, timeout=args.timeout) as registry:
            skills = registry.search_skills(capability=args.capability)
    except RegistryClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not skills:
        print(f"No skills registered on {args.url}.")
        return 0
    print(f"{len(skills)} skill(s) on {args.url}:")
    for entry in skills:
        skill = entry["skill"]
        caps = ", ".join(skill["capabilities"]) or "-"
        print(f"  - {skill['name']}: {skill['description']} [{caps}] -> {entry['node_url']}")
    return 0


# --------------------------------------------------------------------------- #
# GeoTask 运维命令
# --------------------------------------------------------------------------- #
# 为什么 CLI 只做"看 + 对账"，不做提交/取消：
# GeoTask 的取消是**协作式**的——请求取消只是置一个标志，真正生效要靠**拥有该
# 任务的进程**在步骤边界检查它。另一个进程读同一个状态文件看到的是快照，
# 置了标志也不会有人去读，于是"取消成功"会是个谎。
# 因此提交与取消留在拥有任务的入口（HTTP API / agent），CLI 负责事后核查，
# 其中 `reconcile` 正是"进程崩溃后不许把死任务报成 running"那条契约的运维工具。
def _open_task_store(args: argparse.Namespace) -> Any:
    from .geotask import JsonTaskStore

    path = Path(args.state)
    if not path.exists():
        return None
    return JsonTaskStore(path)


def _task_state_counts(tasks: list[Any]) -> str:
    counts: dict[str, int] = {}
    for task in tasks:
        counts[task.state.value] = counts.get(task.state.value, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))


def cmd_task_list(args: argparse.Namespace) -> int:
    store = _open_task_store(args)
    if store is None:
        print(f"没有任务状态文件: {args.state}")
        print("它由运行中的服务产生（配置 JsonTaskStore 的那个进程）。")
        return 0
    tasks = store.list(limit=args.limit)
    if args.json:
        print(json.dumps([t.to_dict() for t in tasks], indent=2, ensure_ascii=False))
        return 0
    if not tasks:
        print(f"状态文件里没有任务: {args.state}")
        return 0
    print(f"{len(tasks)} 个任务（{_task_state_counts(tasks)}）")
    print()
    print(f"  {'task_id':34} {'state':10} {'kind':10} {'try':>3} {'progress':>8}  description")
    print(f"  {'-' * 34} {'-' * 10} {'-' * 10} {'-' * 3} {'-' * 8}  {'-' * 20}")
    for task in tasks:
        print(
            f"  {task.task_id:34} {task.state.value:10} {task.kind.value:10} "
            f"{task.attempt:>3} {task.progress:>8.2f}  {task.description}"
        )
    return 0


def cmd_task_show(args: argparse.Namespace) -> int:
    store = _open_task_store(args)
    if store is None:
        print(f"没有任务状态文件: {args.state}", file=sys.stderr)
        return 1
    task = store.get(args.task_id)
    if task is None:
        print(f"ERROR: 未知任务 {args.task_id}", file=sys.stderr)
        return 1
    events, latest = store.events_since(args.task_id)
    if args.json:
        print(
            json.dumps(
                {"task": task.to_dict(), "events": events, "latest_seq": latest},
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    data = task.to_dict()
    print("=" * 78)
    print(f" 任务 {task.task_id}    {task.state.value}    {task.kind.value}")
    print("=" * 78)
    print()
    for key in (
        "description",
        "attempt",
        "progress",
        "message",
        "scheduled_to",
        "lease_expires_at",
        "created_at",
        "started_at",
        "finished_at",
    ):
        print(f"  {key:16}: {data.get(key)}")
    if task.error:
        print(
            f"  {'error.code':16}: {task.error.code}"
            f"{'（可重试）' if task.error.retryable else '（不可重试）'}"
        )
        print(f"  {'error.message':16}: {task.error.message}")
    if task.depends_on:
        print(f"  {'depends_on':16}: {', '.join(task.depends_on)}")
    if task.result:
        print(f"  {'outputs':16}: {json.dumps(task.result.outputs, ensure_ascii=False)[:200]}")
    print(f"  {'events':16}: {latest} 条（seq 1..{latest}）")
    return 0


def cmd_task_events(args: argparse.Namespace) -> int:
    store = _open_task_store(args)
    if store is None:
        print(f"没有任务状态文件: {args.state}", file=sys.stderr)
        return 1
    if store.get(args.task_id) is None:
        print(f"ERROR: 未知任务 {args.task_id}", file=sys.stderr)
        return 1
    from .geotask import EventHistoryGone

    try:
        events, latest = store.events_since(args.task_id, since=args.since)
    except EventHistoryGone as exc:
        # 事件历史被保留窗口裁掉了：必须报错，不能静默从头开始（会让客户端重复处理）
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"events": events, "latest_seq": latest}, indent=2, ensure_ascii=False))
        return 0
    if not events:
        print(f"没有 seq > {args.since} 的事件（最新 seq={latest}）")
        return 0
    print(f"{len(events)} 条事件（since={args.since}, latest={latest}）")
    print()
    for event in events:
        data = event["data"]
        detail = data.get("to") or data.get("message") or data.get("code") or ""
        if event["event"] == "task.progress":
            detail = f"{data.get('progress', 0):.2f} {data.get('message', '')}".strip()
        print(f"  #{event['seq']:<4} try={event['attempt']} {event['event']:20} {detail}")
    return 0


def cmd_task_reconcile(args: argparse.Namespace) -> int:
    """对状态文件做重启对账：没有存活执行者的任务不许继续报 running。"""
    store = _open_task_store(args)
    if store is None:
        print(f"没有任务状态文件: {args.state}", file=sys.stderr)
        return 1
    report = store.reconcile(now=args.now)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    print("=" * 78)
    print(" GeoTask 重启对账")
    print("=" * 78)
    print()
    print(f"  检查了 {report['checked']} 个 scheduled/running 任务")
    print(f"  退回队列 {report['requeued']} 个（还有重试余量）")
    print(f"  判为失败 {report['failed']} 个（executor_lost：执行者已不在）")
    if not report["checked"]:
        print()
        print("  没有需要处理的任务。")
    return 0


def cmd_inspector(args: argparse.Namespace) -> int:
    from .geomcp import GeoMCPClient, GeoMCPClientError

    try:
        with GeoMCPClient(args.url, timeout=args.timeout) as client:
            health = client.health()
            caps = client.capabilities()
            described = client.describe()
    except GeoMCPClientError as exc:
        print(f"ERROR: cannot inspect {args.url}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        import json

        print(json.dumps({"health": health, "capabilities": caps}, indent=2))
        return 0

    print(f"GeoMCP Inspector — {args.url}")
    print(f"  node:      {health.get('node')}")
    print(f"  status:    {health.get('status')} (protocol {caps.get('version')})")
    print(f"  methods:   {', '.join(caps.get('methods', []))}")
    tools = caps.get("tools", [])
    if tools:
        print(f"  tools ({len(tools)}):")
        for tool in tools:
            print(f"    - {tool['name']}: {tool['description']}")
    skills = caps.get("skills", [])
    if skills:
        print(f"  skills ({len(skills)}):")
        for skill in skills:
            print(f"    - {skill['name']}: {skill['description']}")
    cards = described.get("geocards", [])
    if cards:
        print(f"  geocards ({len(cards)}):")
        for card in cards:
            print(f"    - {card['id']} ({card['type']}) — {card['name']}")
    return 0


def cmd_demo_federated(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.federated.run_demo as federated

    federated.run(
        registry_port=args.registry_port,
        node_port=args.node_port,
        output_dir=args.output,
    )
    return 0


def cmd_demo_stac_real(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.stac_real.run_demo as stac_real

    stac_real.run(output_dir=args.output, item_url=args.item)
    return 0


def cmd_agent_run(args: argparse.Namespace) -> int:
    from .agent import ExecutionError, GeoAgentPlanner, Goal, PlanExecutor

    spatial: dict[str, Any] = {}
    if args.bbox:
        try:
            spatial["bbox"] = [float(x) for x in args.bbox.split(",")]
        except ValueError:
            print("ERROR: --bbox must be 'w,s,e,n'", file=sys.stderr)
            return 1
        if args.crs:
            spatial["crs"] = args.crs
    windows: list[dict[str, str]] = []
    for window in args.window or []:
        start, _, end = window.partition("/")
        if not start or not end:
            print("ERROR: --window must be 'START/END'", file=sys.stderr)
            return 1
        windows.append({"start": start, "end": end})
    params: dict[str, Any] = {}
    for kv in args.param or []:
        key, _, value = kv.partition("=")
        if not key:
            print(f"ERROR: --param must be 'key=value', got {kv!r}", file=sys.stderr)
            return 1
        params[key.strip()] = value.strip()

    goal = Goal(
        capability=args.capability,
        skill=args.skill,
        spatial=spatial,
        temporal_steps=windows,
        required_bands=[b for b in (args.bands or "").split(",") if b],
        params=params,
        label=args.label or args.capability,
    )
    try:
        plan = GeoAgentPlanner(args.registry, timeout=args.timeout).plan(goal)
    except ExecutionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Goal: {plan.goal.get('label')} (capability={goal.capability})")
    print(f"Planned {len(plan.steps)} step(s) via {args.registry}:")
    for step in plan.steps:
        print(f"  {step.step_id}. {step.description} -> {step.node_url}")
    print("\nExecuting...")
    with PlanExecutor(args.registry, timeout=args.timeout) as executor:
        plan = executor.run(plan)
    for step in plan.steps:
        print(f"  step {step.step_id}: {step.status}" + (f"  ({step.error})" if step.error else ""))
    if plan.failed:
        print(f"\nERROR: {plan.failed}/{len(plan.steps)} step(s) failed", file=sys.stderr)
        return 1
    print(f"\nAll {plan.done} step(s) completed successfully.")
    return 0


def cmd_agent_ask(args: argparse.Namespace) -> int:
    """Translate a natural-language request with an LLM, then plan+execute."""
    from .agent import (
        ExecutionError,
        LLMConfig,
        LLMGoalPlanner,
        run_goal,
    )
    from .registry import RegistryClient

    # Ground the LLM with the registry's actual capabilities and skills.
    capabilities: list[str] = []
    skills: list[str] = []
    try:
        with RegistryClient(args.registry, timeout=args.timeout) as registry:
            for entry in registry.list_skills():
                skills.append(entry["skill"]["name"])
                for cap in entry["skill"].get("capabilities", []):
                    if cap not in capabilities:
                        capabilities.append(cap)
    except Exception as exc:  # noqa: BLE001 - grounding is best-effort
        print(f"WARNING: registry grounding failed ({exc}); continuing", file=sys.stderr)

    config = LLMConfig(
        base_url=args.llm_base_url,
        api_key=args.llm_api_key or os.environ.get("GEONEXUS_LLM_API_KEY", ""),
        model=args.llm_model,
    )
    try:
        with LLMGoalPlanner(config=config) as planner:
            goal = planner.plan(
                args.goal_text,
                available_capabilities=capabilities,
                available_skills=skills,
            )
    except ExecutionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Translated goal: {goal.model_dump(exclude_none=True)}")
    try:
        plan = run_goal(goal, args.registry, timeout=args.timeout)
    except ExecutionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Planned {len(plan.steps)} step(s):")
    for step in plan.steps:
        print(f"  {step.step_id}. {step.description} -> {step.node_url} ({step.status})")
    for step in plan.steps:
        if step.error:
            print(f"  step {step.step_id} error: {step.error}", file=sys.stderr)
    if plan.failed:
        print(f"ERROR: {plan.failed}/{len(plan.steps)} step(s) failed", file=sys.stderr)
        return 1
    print(f"All {plan.done} step(s) completed successfully.")
    return 0


def cmd_mcp_run(args: argparse.Namespace) -> int:
    from .geonode import GeoNode
    from .mcp_adapter import run_stdio

    node = GeoNode(name=args.name)
    if not args.bare:
        # Progress messages must not pollute the stdio protocol stream.
        _register_demo_assets(node, out=sys.stderr)
    print("Starting MCP stdio bridge (GeoMCP over Model Context Protocol)...", file=sys.stderr)
    run_stdio(node.server)
    return 0


def cmd_mcp_serve(args: argparse.Namespace) -> int:
    from .geonode import GeoNode
    from .mcp_adapter import run_http

    node = GeoNode(name=args.name, api_keys=_node_api_keys(args), allow_insecure=args.insecure)
    refused = _refuse_insecure_bind(node, args.host)
    if refused is not None:
        return refused
    if not args.bare:
        _register_demo_assets(node)
    print(f"Starting MCP Streamable HTTP bridge on {args.host}:{args.port}{args.path} ...")
    run_http(node.server, host=args.host, port=args.port, path=args.path)
    return 0


def cmd_mcp_import(args: argparse.Namespace) -> int:
    """Import tools from an external MCP server as GeoSkills (V1.1)."""
    from .geonode import GeoNode
    from .mcp_client import MCPToolClient

    if args.http:
        client = MCPToolClient.http(args.http, name=args.name)
    else:
        client = MCPToolClient.stdio(args.command, *args.args, name=args.name)

    node = GeoNode(name=args.node_name)
    try:
        skills = client.register_into(node, prefix=args.prefix or "")
    except Exception as exc:  # noqa: BLE001 - surface connection failures
        print(f"ERROR: MCP import failed: {exc}", file=sys.stderr)
        return 1
    print(f"Imported {len(skills)} MCP tool(s) as GeoSkills:")
    for skill in skills:
        print(f"  - {skill.name}  ({skill.mcp_source})")
    if args.list_only:
        return 0
    print(f"Node '{node.name}' now exposes {len(skills)} imported skill(s).")
    return 0


def cmd_demo_agent(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.agent.run_demo as agent_demo

    agent_demo.run(
        registry_port=args.registry_port,
        node_port=args.node_port,
        output_dir=args.output,
    )
    return 0


def cmd_demo_ogc_process(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.ogc_process.run_demo as ogc_demo

    ogc_demo.run(node_port=args.node_port, remote=args.remote, process=args.process)
    return 0


def cmd_card_import_ogc_coverage(args: argparse.Namespace) -> int:
    from .adapters import OgcAdapterError, fetch_ogc_coverage_metadata

    try:
        card = fetch_ogc_coverage_metadata(args.url, args.collection, timeout=args.timeout)
    except OgcAdapterError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    _print_imported_card(card, args.collection, "OGC coverage")
    print(f"  bands:       {card.band_names() or '-'}")
    if args.output:
        card.save(args.output)
        print(f"  saved to:    {args.output}")
    return 0


def cmd_card_import_ogc_records(args: argparse.Namespace) -> int:
    """Import OGC API - Records (catalogue) as GeoCards (V1.1)."""
    from .adapters import (
        OgcAdapterError,
        fetch_ogc_record,
        list_ogc_records,
        ogc_record_to_geocard,
    )

    try:
        if args.record:
            if args.collection:
                data = fetch_ogc_record(
                    args.url, args.record, collection_id=args.collection, timeout=args.timeout
                )
            else:
                data = fetch_ogc_record(args.url, args.record, timeout=args.timeout)
            card = ogc_record_to_geocard(data, args.url)
            _print_imported_card(card, args.record, "OGC record")
            if args.output:
                card.save(args.output)
                print(f"  saved to:    {args.output}")
            return 0
        records = list_ogc_records(
            args.url,
            collection_id=args.collection,
            limit=args.limit,
            bbox=args.bbox,
            q=args.query,
            timeout=args.timeout,
        )
    except OgcAdapterError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not records:
        print("No records found.")
        return 0
    print(f"Found {len(records)} record(s):")
    for record in records:
        card = ogc_record_to_geocard(record, args.url)
        print(f"  - {card.id}: {card.name}  ({card.description[:60]})")
    if args.output:
        # Save the first record to the output file (single-card output).
        card = ogc_record_to_geocard(records[0], args.url)
        card.save(args.output)
        print(f"  saved first record to: {args.output}")
    return 0


def cmd_card_import_ogc_tiles(args: argparse.Namespace) -> int:
    """Import OGC API - Tiles / Maps / Styles as GeoCards (V1.1)."""
    from .adapters import (
        OgcAdapterError,
        fetch_ogc_style,
        fetch_ogc_tileset,
        ogc_style_to_geocard,
        ogc_tileset_to_geocard,
    )

    try:
        if args.tileset:
            data = fetch_ogc_tileset(
                args.url, args.tileset, collection_id=args.collection, timeout=args.timeout
            )
            card = ogc_tileset_to_geocard(data, args.url)
            _print_imported_card(card, args.tileset, "OGC tileset")
        elif args.style:
            data = fetch_ogc_style(
                args.url, args.style, collection_id=args.collection, timeout=args.timeout
            )
            card = ogc_style_to_geocard(data, args.url)
            _print_imported_card(card, args.style, "OGC style")
        else:
            print("ERROR: pass --tileset or --style (or omit for both)", file=sys.stderr)
            return 1
    except OgcAdapterError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.output:
        card.save(args.output)
        print(f"  saved to:    {args.output}")
    return 0


def cmd_card_import_ogc_legacy(args: argparse.Namespace) -> int:
    """Import WMS / WMTS layers as GeoCards (V1.1)."""
    from .adapters import (
        OgcLegacyError,
        list_wms_layers,
        list_wmts_layers,
        wms_layer_to_geocard,
        wmts_layer_to_geocard,
    )

    try:
        to_card: Any
        if args.service == "wms":
            layers = list_wms_layers(args.url, timeout=args.timeout)
            to_card = wms_layer_to_geocard
        else:
            layers = list_wmts_layers(args.url, timeout=args.timeout)
            to_card = wmts_layer_to_geocard
    except OgcLegacyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not layers:
        print("No layers found.")
        return 0
    print(f"Found {len(layers)} {args.service.upper()} layer(s):")
    cards = []
    for layer in layers:
        card = to_card(layer, args.url)
        cards.append(card)
        print(f"  - {card.id}: {card.name}")
    if args.output:
        cards[0].save(args.output)
        print(f"  saved first layer to: {args.output}")
    return 0


def cmd_demo_ogc_coverage(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.ogc_coverage.run_demo as coverage_demo

    coverage_demo.run(node_port=args.node_port, remote=args.remote, output=args.output)
    return 0


def cmd_demo_ogc_pipeline(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.ogc_pipeline.run_demo as pipeline_demo

    pipeline_demo.run(registry_port=args.registry_port, node_port=args.node_port)
    return 0


def cmd_demo_federation_deep(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.federation_deep.run_demo as deep_demo

    deep_demo.run(
        registry_port=args.registry_port,
        node_a_port=args.node_a_port,
        node_b_port=args.node_b_port,
    )
    return 0


def cmd_ggihs_start(args: argparse.Namespace) -> int:
    from .ggihs import GGIHSService

    print(
        f"Starting GGIHS on {args.host}:{args.port} aggregating "
        f"{len(args.registry)} registry/registries (live_probe={args.live_probe}) ..."
    )
    GGIHSService(
        registries=args.registry,
        name=args.name,
        live_probe=args.live_probe,
        probe_timeout=args.probe_timeout,
    ).run(host=args.host, port=args.port)
    return 0


def cmd_web_start(args: argparse.Namespace) -> int:
    from .web import JWTConfig, WebConfig, run_web

    jwt = JWTConfig(secret=args.jwt_secret)
    users = dict(_split_users(args.user))
    config = WebConfig(
        registry_url=args.registry,
        jwt=jwt,
        default_node_url=args.node,
        node_api_keys=dict(_split_node_keys(args.node_api_key)),
        users=users,
    )
    print(
        f"Starting GeoNexus Web BFF on {args.host}:{args.port} "
        f"(registry={args.registry}, node={args.node or 'none'}) ..."
    )
    if not users:
        # 说清楚为什么：登录接口没有可用凭据，所有需要 JWT 的路由都进不去。
        print(
            "WARNING: no --user given, so /api/auth/login cannot succeed and "
            "every JWT-protected route is unreachable. Add e.g. --user admin=admin.",
            file=sys.stderr,
        )
    run_web(config, host=args.host, port=args.port, cors_origins=args.cors_origin)
    return 0


def _split_node_keys(pairs: list[str] | None) -> list[tuple[str, str]]:
    """Parse ``node_url=api_key`` pairs into (url, key) tuples."""
    result: list[tuple[str, str]] = []
    for pair in pairs or []:
        if "=" not in pair:
            raise SystemExit(f"ERROR: --node-api-key expects URL=KEY, got {pair!r}")
        url, key = pair.split("=", 1)
        result.append((url, key))
    return result


def _split_users(pairs: list[str] | None) -> list[tuple[str, str]]:
    """Parse ``username=password`` pairs for the Web layer's demo login.

    ``WebConfig.users`` has no default, so without this the login endpoint can
    only answer "Invalid credentials" and every authenticated route is
    unreachable in a local run.
    """
    result: list[tuple[str, str]] = []
    for pair in pairs or []:
        if "=" not in pair:
            raise SystemExit(f"ERROR: --user expects USERNAME=PASSWORD, got {pair!r}")
        username, password = pair.split("=", 1)
        if not username or not password:
            raise SystemExit(f"ERROR: --user needs a non-empty username and password, got {pair!r}")
        result.append((username, password))
    return result


def cmd_demo_ggihs(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.ggihs.run_demo as ggihs_demo

    ggihs_demo.run(
        registry_a_port=args.registry_a_port,
        registry_b_port=args.registry_b_port,
        node_a_port=args.node_a_port,
        node_b_port=args.node_b_port,
        ggihs_port=args.ggihs_port,
    )
    return 0


def cmd_card_export_stac(args: argparse.Namespace) -> int:
    from .adapters import geocard_to_stac_item, save_stac_item
    from .geocard import GeoCardError, load_geocard

    try:
        card = load_geocard(args.file)
    except GeoCardError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    item = geocard_to_stac_item(card, collection=args.collection)
    out = args.output or f"{card.id}.stac-item.json"
    save_stac_item(item, out)
    print(f"Exported GeoCard '{card.id}' as STAC Item -> {out}")
    print(f"  stac id:   {item['id']}")
    print(f"  bbox:      {item.get('bbox')}")
    print(f"  assets:    {list(item['assets'].keys())}")
    print(f"  collection:{args.collection or '-'}")
    return 0


def cmd_demo_stac_write(args: argparse.Namespace) -> int:
    examples_dir = _find_examples_dir()
    if examples_dir is None:
        print(
            "ERROR: could not locate the bundled examples. "
            "Run from the GeoNexus core directory or set GEONEXUS_EXAMPLES_DIR.",
            file=sys.stderr,
        )
        return 1
    sys.path.insert(0, str(examples_dir.parent))
    import examples.case_studies.legacy.stac_write.run_demo as stac_write_demo

    stac_write_demo.run(output_dir=args.output)
    return 0


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="geonexus",
        description="GeoNexus Reference Stack MVP - GeoCard, GeoMCP, GeoNode, GeoSkill",
    )
    parser.add_argument("--verbose", action="store_true", help="Verbose logging")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("version", help="Print the geonexus version").set_defaults(func=cmd_version)

    card = sub.add_parser("card", help="GeoCard commands")
    card_sub = card.add_subparsers(dest="card_command", required=True)
    p_validate = card_sub.add_parser("validate", help="Validate a GeoCard file")
    p_validate.add_argument("file", help="Path to a .yaml/.yml/.json GeoCard")
    p_validate.set_defaults(func=cmd_card_validate)
    p_inspect = card_sub.add_parser("inspect", help="Print a GeoCard file")
    p_inspect.add_argument("file", help="Path to a GeoCard file")
    p_inspect.set_defaults(func=cmd_card_inspect)
    p_stac = card_sub.add_parser(
        "import-stac", help="Import a STAC Item (URL or file) as a GeoCard"
    )
    p_stac.add_argument("source", help="STAC Item URL or local .json path")
    p_stac.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_stac.add_argument("--node", help="Endpoint to record in access.endpoint")
    p_stac.add_argument("--timeout", type=float, default=30.0)
    p_stac.set_defaults(func=cmd_card_import_stac)

    p_ogc = card_sub.add_parser(
        "import-ogc", help="Import an OGC API Features collection/item as a GeoCard"
    )
    p_ogc.add_argument("url", help="OGC API root URL, e.g. https://demo.pygeoapi.io/master")
    p_ogc.add_argument("--collection", help="Collection id")
    p_ogc.add_argument("--feature", help="Feature id (imports one item)")
    p_ogc.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc.add_argument("--timeout", type=float, default=30.0)
    p_ogc.set_defaults(func=cmd_card_import_ogc)

    p_ogc_process = card_sub.add_parser(
        "import-ogc-process",
        help="Import an OGC API - Processes process as a skill GeoCard",
    )
    p_ogc_process.add_argument("url", help="OGC API root URL")
    p_ogc_process.add_argument("--process", required=True, help="Process id")
    p_ogc_process.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc_process.add_argument("--timeout", type=float, default=30.0)
    p_ogc_process.set_defaults(func=cmd_card_import_ogc_process)

    p_ogc_cov = card_sub.add_parser(
        "import-ogc-coverage",
        help="Import OGC API - Coverages metadata as a GeoCard",
    )
    p_ogc_cov.add_argument("url", help="OGC API root URL")
    p_ogc_cov.add_argument("--collection", required=True, help="Coverage collection id")
    p_ogc_cov.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc_cov.add_argument("--timeout", type=float, default=30.0)
    p_ogc_cov.set_defaults(func=cmd_card_import_ogc_coverage)

    p_ogc_records = card_sub.add_parser(
        "import-ogc-records",
        help="Import OGC API - Records (catalogue) as GeoCards (V1.1)",
    )
    p_ogc_records.add_argument("url", help="OGC API - Records root URL")
    p_ogc_records.add_argument("--record", help="Import one record by id")
    p_ogc_records.add_argument("--collection", help="Records collection id")
    p_ogc_records.add_argument("--limit", type=int, default=50)
    p_ogc_records.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"))
    p_ogc_records.add_argument("--query", help="Free-text search (q=)")
    p_ogc_records.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc_records.add_argument("--timeout", type=float, default=30.0)
    p_ogc_records.set_defaults(func=cmd_card_import_ogc_records)

    p_ogc_tiles = card_sub.add_parser(
        "import-ogc-tiles",
        help="Import OGC API - Tiles / Maps / Styles as GeoCards (V1.1)",
    )
    p_ogc_tiles.add_argument("url", help="OGC API root URL")
    p_ogc_tiles.add_argument("--tileset", help="Import one tileset by id")
    p_ogc_tiles.add_argument("--style", help="Import one style by id")
    p_ogc_tiles.add_argument("--collection", help="Parent collection id")
    p_ogc_tiles.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc_tiles.add_argument("--timeout", type=float, default=30.0)
    p_ogc_tiles.set_defaults(func=cmd_card_import_ogc_tiles)

    p_ogc_legacy = card_sub.add_parser(
        "import-ogc-legacy",
        help="Import WMS / WMTS layers as GeoCards (V1.1)",
    )
    p_ogc_legacy.add_argument("url", help="WMS or WMTS GetCapabilities URL")
    p_ogc_legacy.add_argument(
        "--service", choices=["wms", "wmts"], default="wms", help="Service type"
    )
    p_ogc_legacy.add_argument("--output", help="Save the card to this .yaml/.json file")
    p_ogc_legacy.add_argument("--timeout", type=float, default=30.0)
    p_ogc_legacy.set_defaults(func=cmd_card_import_ogc_legacy)

    p_stac_export = card_sub.add_parser(
        "export-stac", help="Export a GeoCard file as a STAC Item (V1.0+)"
    )
    p_stac_export.add_argument("file", help="Path to a .yaml/.yml/.json GeoCard")
    p_stac_export.add_argument("--output", help="Output .json path")
    p_stac_export.add_argument("--collection", help="STAC collection id")
    p_stac_export.set_defaults(func=cmd_card_export_stac)
    # GeoCard 1.1 lifecycle: generate / assess / disclose / diff / revise / ISO / publish
    from .card_lifecycle import add_commands as _add_card_lifecycle

    _add_card_lifecycle(card_sub)

    recipe = sub.add_parser("recipe", help="Recipe commands (V1.1): the executable side")
    recipe_sub = recipe.add_subparsers(dest="recipe_command", required=True)
    p_rec_validate = recipe_sub.add_parser("validate", help="Validate a recipe file")
    p_rec_validate.add_argument("file", help="Path to a .yaml/.yml/.json recipe")
    p_rec_validate.set_defaults(func=cmd_recipe_validate)
    p_rec_inspect = recipe_sub.add_parser("inspect", help="Print a recipe file as JSON")
    p_rec_inspect.add_argument("file", help="Path to a recipe file")
    p_rec_inspect.set_defaults(func=cmd_recipe_inspect)
    p_rec_plan = recipe_sub.add_parser(
        "plan", help="Materialise recipe + params into a run (task graph)"
    )
    p_rec_plan.add_argument("file", help="Path to a recipe file")
    p_rec_plan.add_argument(
        "--param",
        action="append",
        default=None,
        metavar="NAME=VALUE",
        help="Parameter value (repeatable). JSON is accepted for list/dict values.",
    )
    p_rec_plan.add_argument("--run-id", default="run", help="Run identity; enters every task id")
    p_rec_plan.add_argument("--json", action="store_true", help="Print the plan as JSON")
    p_rec_plan.set_defaults(func=cmd_recipe_plan)
    p_rec_register = recipe_sub.add_parser("register", help="Register a recipe in a catalogue")
    p_rec_register.add_argument("file", help="Path to a recipe file")
    p_rec_register.add_argument("--catalogue", help="Local JSON catalogue path")
    p_rec_register.add_argument(
        "--url", help="Running registry base URL (alternative to --catalogue)"
    )
    p_rec_register.add_argument("--api-key", help="X-API-Key, when the registry requires one")
    p_rec_register.add_argument("--provider", help="Provider endpoint recorded with the recipe")
    p_rec_register.add_argument(
        "--status", default="approved", choices=["pending", "approved", "rejected"]
    )
    p_rec_register.add_argument("--by", help="Who submitted it (recorded in review history)")
    p_rec_register.add_argument("--replace", action="store_true", help="Overwrite an existing id")
    p_rec_register.set_defaults(func=cmd_recipe_register)
    p_rec_search = recipe_sub.add_parser("search", help="Search a recipe catalogue")
    p_rec_search.add_argument("query", nargs="?", default="", help="Free-text query")
    p_rec_search.add_argument("--catalogue", help="Local JSON catalogue path")
    p_rec_search.add_argument(
        "--url", help="Running registry base URL (alternative to --catalogue)"
    )
    p_rec_search.add_argument("--api-key", help="X-API-Key, when the registry requires one")
    p_rec_search.add_argument(
        "--status", help="Filter by review status (local catalogue mode; default: all)"
    )
    p_rec_search.add_argument("--namespace", help="Filter by namespace")
    p_rec_search.add_argument("--tag", help="Filter by tag")
    p_rec_search.add_argument("--param", help="Only recipes that accept this parameter")
    p_rec_search.add_argument(
        "--output-role", help="Only recipes delivering an output with this role"
    )
    p_rec_search.add_argument("--approved-only", action="store_true")
    p_rec_search.add_argument("--limit", type=int, default=None)
    p_rec_search.add_argument("--json", action="store_true")
    p_rec_search.set_defaults(func=cmd_recipe_search)
    p_rec_fork = recipe_sub.add_parser(
        "fork", help="Fork a recipe: new address, your parameters, source untouched"
    )
    p_rec_fork.add_argument(
        "address", help="Source address, e.g. recipe://ns/name (version optional)"
    )
    p_rec_fork.add_argument("--catalogue", help="Local JSON catalogue path")
    p_rec_fork.add_argument("--url", help="Running registry base URL (alternative to --catalogue)")
    p_rec_fork.add_argument("--api-key", help="X-API-Key, when the registry requires one")
    p_rec_fork.add_argument("--namespace", help="Namespace of the fork (default: same as source)")
    p_rec_fork.add_argument("--name", help="Name of the fork (default: <source>-fork)")
    p_rec_fork.add_argument("--version", help="Version of the fork (default: 1.0.0)")
    p_rec_fork.add_argument("--title", help="Human-readable name of the fork")
    p_rec_fork.add_argument(
        "--set",
        action="append",
        default=None,
        metavar="NAME=VALUE",
        help="Change a reusable parameter's default (repeatable)",
    )
    p_rec_fork.add_argument(
        "--fix",
        action="append",
        default=None,
        metavar="NAME=VALUE",
        help="Pin a parameter as fixed (repeatable)",
    )
    p_rec_fork.add_argument("--output", help="Write the fork to this .yaml/.json file")
    p_rec_fork.add_argument(
        "--no-register", action="store_true", help="Do not add it to the catalogue"
    )
    p_rec_fork.add_argument(
        "--allow-unapproved", action="store_true", help="Fork from a recipe that is not approved"
    )
    p_rec_fork.set_defaults(func=cmd_recipe_fork)

    node = sub.add_parser("node", help="GeoNode commands")
    node_sub = node.add_subparsers(dest="node_command", required=True)
    p_start = node_sub.add_parser("start", help="Start the Local GeoNode (blocking)")
    p_start.add_argument("--host", default="127.0.0.1")
    p_start.add_argument("--port", type=int, default=8787)
    _add_node_auth_args(p_start)
    p_start.add_argument("--name", default="local-node")
    p_start.add_argument("--bare", action="store_true", help="Start without bundled demo assets")
    p_start.add_argument(
        "--registry",
        default=None,
        metavar="URL",
        help="Advertise this node's cards at a GeoCard Registry",
    )
    p_start.add_argument(
        "--recipes",
        default=None,
        metavar="PATH",
        help="Recipe catalogue JSON; enables geo.plan on this node (V1.1)",
    )
    p_start.add_argument(
        "--gaag-db",
        default=None,
        metavar="PATH",
        help="GAAG contract registry SQLite file; enables V2 contract_binding on this node",
    )
    p_start.add_argument(
        "--ogc-process",
        action="append",
        default=None,
        metavar="URL::PROCESS_ID",
        help="Register a remote OGC API - Processes process as a skill "
        "(repeatable, V1.0 write-side bridge)",
    )
    p_start.set_defaults(func=cmd_node_start)

    market = sub.add_parser("market", help="Public product market (installable plugin packages)")
    market_sub = market.add_subparsers(dest="market_command", required=True)
    p_pub = market_sub.add_parser("publish", help="Publish a plugin entry (lands pending)")
    p_pub.add_argument("--registry-url", default="http://127.0.0.1:8790")
    p_pub.add_argument("--name", required=True)
    p_pub.add_argument("--version", required=True)
    p_pub.add_argument(
        "--install-ref",
        required=True,
        help="wheel/sdist URL (sha256 required) or pip requirement string",
    )
    p_pub.add_argument(
        "--file",
        default=None,
        help="local wheel/sdist to hash for sha256 (recommended for URL refs)",
    )
    p_pub.add_argument("--plane", choices=["server", "client"], default="server")
    p_pub.add_argument("--description", default="")
    p_pub.add_argument("--tags", default="")
    p_pub.add_argument("--api-key", default=None)
    p_pub.add_argument("--json", action="store_true")
    p_pub.set_defaults(func=cmd_market, market_command="publish")
    p_se = market_sub.add_parser("search", help="Search/list market entries")
    p_se.add_argument("query", nargs="?", default="")
    p_se.add_argument(
        "--status", choices=["approved", "pending", "rejected", "all"], default="approved"
    )
    p_se.add_argument("--registry-url", default="http://127.0.0.1:8790")
    p_se.add_argument("--api-key", default=None)
    p_se.add_argument("--json", action="store_true")
    p_se.set_defaults(func=cmd_market, market_command="search")
    p_in = market_sub.add_parser("install", help="Install an approved plugin entry")
    p_in.add_argument("package", help="name or name@version")
    p_in.add_argument("--registry-url", default="http://127.0.0.1:8790")
    p_in.add_argument("--target", default=None, help="pip --target dir (managed installs)")
    p_in.add_argument("--api-key", default=None)
    p_in.add_argument("--json", action="store_true")
    p_in.set_defaults(func=cmd_market, market_command="install")
    p_un = market_sub.add_parser("uninstall", help="Uninstall a plugin")
    p_un.add_argument("package")
    p_un.add_argument("--target", default=None)
    p_un.add_argument("--json", action="store_true")
    p_un.set_defaults(func=cmd_market, market_command="uninstall")

    reg = sub.add_parser("register", help="Lightweight third-party asset registration wizard")
    reg.add_argument("target", help="URL or local path of the asset to register")
    reg.add_argument(
        "--to",
        choices=["dry", "registry", "platform"],
        default="dry",
        help="where to submit (default: dry-run, nothing is published)",
    )
    reg.add_argument("--registry-url", default="http://127.0.0.1:8790")
    reg.add_argument("--platform-url", default="http://127.0.0.1:3302")
    reg.add_argument("--token", default=None, help="platform bearer token")
    reg.add_argument("--login", default=None, help="platform login as user:password")
    reg.add_argument(
        "--status",
        choices=["pending", "approved"],
        default="pending",
        help="review status on submit (default pending: registration is not publication)",
    )
    reg.add_argument("--node-url", default=None, help="node that serves the asset, if any")
    reg.add_argument(
        "--set",
        action="append",
        default=None,
        help="override field as key=value (name/license/sensitivity/provider/id/...)",
    )
    reg.add_argument("-i", "--interactive", action="store_true", help="ask the human judgements")
    reg.add_argument("--json", action="store_true", help="machine-readable output")
    reg.set_defaults(func=cmd_register)

    registry = sub.add_parser("registry", help="Shared GeoCard Registry commands")
    registry_sub = registry.add_subparsers(dest="registry_command", required=True)
    p_reg_start = registry_sub.add_parser("start", help="Start the registry service")
    p_reg_start.add_argument("--host", default="127.0.0.1")
    p_reg_start.add_argument("--port", type=int, default=8790)
    p_reg_start.add_argument("--name", default="geonexus-registry")
    p_reg_start.add_argument(
        "--persist", default=None, help="JSON file to persist cards/skills (V1.0)"
    )
    p_reg_start.add_argument(
        "--recipes",
        default=None,
        metavar="PATH",
        help="Recipe catalogue JSON (default: <persist>.recipes.json)",
    )
    p_reg_start.add_argument(
        "--api-key", default=None, help="Require X-API-Key on write endpoints (V1.0)"
    )
    p_reg_start.add_argument(
        "--health-probe",
        action="store_true",
        help="Probe node /health in the /nodes view (V1.0+)",
    )
    p_reg_start.add_argument(
        "--peer",
        action="append",
        default=None,
        help="Peer registry URL to sync from (repeatable, V1.0+)",
    )
    p_reg_start.set_defaults(func=cmd_registry_start)
    p_reg_sync = registry_sub.add_parser(
        "sync", help="Pull cards/skills from configured peers (V1.0+)"
    )
    p_reg_sync.add_argument("--url", default="http://127.0.0.1:8790")
    p_reg_sync.add_argument("--api-key", default=None)
    p_reg_sync.add_argument("--timeout", type=float, default=30.0)
    p_reg_sync.set_defaults(func=cmd_registry_sync)
    p_reg_register = registry_sub.add_parser(
        "register", help="Register a GeoCard file at a registry"
    )
    p_reg_register.add_argument("file", help="Path to a GeoCard file")
    p_reg_register.add_argument("--url", default="http://127.0.0.1:8790")
    p_reg_register.add_argument(
        "--node", default="http://127.0.0.1:8787", help="Owning node endpoint"
    )
    p_reg_register.add_argument("--api-key", default=None)
    p_reg_register.set_defaults(func=cmd_registry_register)
    p_reg_search = registry_sub.add_parser(
        "search", help="Search a registry (contract pre-filtering)"
    )
    p_reg_search.add_argument("--url", default="http://127.0.0.1:8790")
    p_reg_search.add_argument("--capability")
    p_reg_search.add_argument("--type")
    p_reg_search.add_argument("--bbox", help="w,s,e,n")
    p_reg_search.add_argument("--crs", default="EPSG:4326")
    p_reg_search.add_argument("--start")
    p_reg_search.add_argument("--end")
    p_reg_search.add_argument("--bands", help="comma-separated required bands")
    p_reg_search.add_argument("--timeout", type=float, default=10.0)
    p_reg_search.set_defaults(func=cmd_registry_search)

    reg_skill = registry_sub.add_parser("skill", help="Skill registry commands")
    reg_skill_sub = reg_skill.add_subparsers(dest="skill_command", required=True)
    p_skill_reg = reg_skill_sub.add_parser("register", help="Register a skill at a registry")
    p_skill_reg.add_argument("name", help="Skill name")
    p_skill_reg.add_argument("--url", default="http://127.0.0.1:8790")
    p_skill_reg.add_argument("--node", default="http://127.0.0.1:8787")
    p_skill_reg.add_argument("--description", default="")
    p_skill_reg.add_argument("--capability", help="Comma-separated capabilities")
    p_skill_reg.add_argument("--api-key", default=None)
    p_skill_reg.add_argument("--timeout", type=float, default=10.0)
    p_skill_reg.set_defaults(func=cmd_registry_skill_register)
    p_skill_list = reg_skill_sub.add_parser(
        "list", help="List skills at a registry (optionally by capability)"
    )
    p_skill_list.add_argument("--url", default="http://127.0.0.1:8790")
    p_skill_list.add_argument("--capability", help="Filter by capability")
    p_skill_list.add_argument("--timeout", type=float, default=10.0)
    p_skill_list.set_defaults(func=cmd_registry_skill_list)

    inspector = sub.add_parser("inspector", help="Inspect a running GeoMCP node / registry")
    inspector.add_argument("url", help="Node URL, e.g. http://127.0.0.1:8787")
    inspector.add_argument("--json", action="store_true", help="Raw JSON output")
    inspector.add_argument("--timeout", type=float, default=10.0)
    inspector.set_defaults(func=cmd_inspector)

    skill = sub.add_parser("skill", help="Skill commands")
    skill_sub = skill.add_subparsers(dest="skill_command", required=True)
    p_skill_list = skill_sub.add_parser("list", help="List skills on a running node")
    p_skill_list.add_argument("--url", default="http://127.0.0.1:8787")
    p_skill_list.add_argument("--timeout", type=float, default=5.0)
    p_skill_list.set_defaults(func=cmd_skill_list)

    demo = sub.add_parser("demo", help="Run a demo")
    demo_sub = demo.add_subparsers(dest="demo_command", required=True)
    p_demo = demo_sub.add_parser(
        "amazon-ndvi", help="Amazon NDVI vegetation-change demo (synthetic data)"
    )
    p_demo.add_argument("--output", default=None, help="Output directory")
    p_demo.add_argument("--port", type=int, default=8787)
    p_demo.add_argument("--no-server", action="store_true", help="Run in-process (no HTTP)")
    p_demo.set_defaults(func=cmd_demo)

    p_fed = demo_sub.add_parser(
        "federated",
        help="Federated demo: registry + data node + pushdown execution",
    )
    p_fed.add_argument("--registry-port", type=int, default=8790)
    p_fed.add_argument("--node-port", type=int, default=8787)
    p_fed.add_argument("--output", default=None, help="Output directory")
    p_fed.set_defaults(func=cmd_demo_federated)

    p_stac_real = demo_sub.add_parser(
        "stac-real",
        help="Real Sentinel-2 data demo (Planetary Computer, network required)",
    )
    p_stac_real.add_argument("--output", default=None)
    p_stac_real.add_argument(
        "--item",
        default=None,
        help="STAC item URL (default: latest Amazon tile on Planetary Computer)",
    )
    p_stac_real.set_defaults(func=cmd_demo_stac_real)

    p_agent = demo_sub.add_parser(
        "agent",
        help="GeoAgent demo: capability-based plan + pushdown execution",
    )
    p_agent.add_argument("--registry-port", type=int, default=8790)
    p_agent.add_argument("--node-port", type=int, default=8787)
    p_agent.add_argument("--output", default=None)
    p_agent.set_defaults(func=cmd_demo_agent)

    p_ogc = demo_sub.add_parser(
        "ogc-process",
        help="OGC write-side bridge demo: geo.execute -> OGC API - Processes",
    )
    p_ogc.add_argument("--node-port", type=int, default=8787)
    p_ogc.add_argument(
        "--remote",
        default=None,
        help="Real OGC API - Processes root (default: local offline mock)",
    )
    p_ogc.add_argument(
        "--process",
        default="echo",
        help="OGC process id (mock: 'echo'; pygeoapi: 'hello-world')",
    )
    p_ogc.set_defaults(func=cmd_demo_ogc_process)

    p_ogc_cov_demo = demo_sub.add_parser(
        "ogc-coverage",
        help="OGC API - Coverages demo: CoverageJSON -> NDVI -> GeoTIFF",
    )
    p_ogc_cov_demo.add_argument("--node-port", type=int, default=8787)
    p_ogc_cov_demo.add_argument(
        "--remote", default=None, help="Real OGC Coverages root (default: offline mock)"
    )
    p_ogc_cov_demo.add_argument("--output", default=None)
    p_ogc_cov_demo.set_defaults(func=cmd_demo_ogc_coverage)

    p_ogc_pipe = demo_sub.add_parser(
        "ogc-pipeline",
        help="GeoAgent pipeline demo: local skills + remote OGC process skills",
    )
    p_ogc_pipe.add_argument("--registry-port", type=int, default=8790)
    p_ogc_pipe.add_argument("--node-port", type=int, default=8787)
    p_ogc_pipe.set_defaults(func=cmd_demo_ogc_pipeline)

    p_fed_deep = demo_sub.add_parser(
        "federation-deep",
        help="GeoNode-to-GeoNode federation: delegation + health-aware discovery",
    )
    p_fed_deep.add_argument("--registry-port", type=int, default=8790)
    p_fed_deep.add_argument("--node-a-port", type=int, default=8787)
    p_fed_deep.add_argument("--node-b-port", type=int, default=8788)
    p_fed_deep.set_defaults(func=cmd_demo_federation_deep)

    ggihs = sub.add_parser("ggihs", help="GGIHS service (V1.0+)")
    ggihs_sub = ggihs.add_subparsers(dest="ggihs_command", required=True)
    p_ggihs_start = ggihs_sub.add_parser(
        "start", help="Start the cross-registry health/catalog aggregator"
    )
    p_ggihs_start.add_argument(
        "--registry", action="append", required=True, help="Registry URL (repeatable)"
    )
    p_ggihs_start.add_argument("--host", default="127.0.0.1")
    p_ggihs_start.add_argument("--port", type=int, default=8800)
    p_ggihs_start.add_argument("--name", default="ggihs")
    p_ggihs_start.add_argument(
        "--live-probe", action="store_true", help="Probe node /health directly"
    )
    p_ggihs_start.add_argument("--probe-timeout", type=float, default=3.0)
    p_ggihs_start.set_defaults(func=cmd_ggihs_start)

    web = sub.add_parser("web", help="GeoNexus Web BFF service (v1.1)")
    web_sub = web.add_subparsers(dest="web_command", required=True)
    p_web_start = web_sub.add_parser(
        "start", help="Start the Web backend-for-frontend (JWT + async tasks)"
    )
    p_web_start.add_argument(
        "--registry", default="http://127.0.0.1:8790", help="Shared GeoCard Registry URL"
    )
    p_web_start.add_argument("--host", default="127.0.0.1")
    p_web_start.add_argument("--port", type=int, default=8900)
    p_web_start.add_argument(
        "--jwt-secret",
        default="geonexus-dev-secret-change-me-0123456789abcdef",
        help="JWT HMAC secret (HS256); set a real secret in production",
    )
    p_web_start.add_argument("--node", default=None, help="Default GeoNode URL for /api/execute")
    p_web_start.add_argument(
        "--node-api-key",
        action="append",
        default=None,
        help="Node credential as URL=KEY (repeatable)",
    )
    p_web_start.add_argument(
        "--user",
        action="append",
        default=None,
        help=(
            "Demo login credential as USERNAME=PASSWORD (repeatable). "
            "Without it /api/auth/login always fails and JWT-protected routes "
            "are unreachable."
        ),
    )
    p_web_start.add_argument(
        "--cors-origin",
        action="append",
        default=None,
        help="Allowed CORS origin (repeatable)",
    )
    p_web_start.set_defaults(func=cmd_web_start)

    p_ggihs_demo = demo_sub.add_parser(
        "ggihs",
        help="GGIHS demo: two federated registries + nodes + health/catalog aggregation",
    )
    p_ggihs_demo.add_argument("--registry-a-port", type=int, default=8790)
    p_ggihs_demo.add_argument("--registry-b-port", type=int, default=8791)
    p_ggihs_demo.add_argument("--node-a-port", type=int, default=8787)
    p_ggihs_demo.add_argument("--node-b-port", type=int, default=8788)
    p_ggihs_demo.add_argument("--ggihs-port", type=int, default=8800)
    p_ggihs_demo.set_defaults(func=cmd_demo_ggihs)

    p_stac_write = demo_sub.add_parser(
        "stac-write",
        help="STAC write-side demo: GeoCard -> STAC Item -> re-import",
    )
    p_stac_write.add_argument("--output", default=None)
    p_stac_write.set_defaults(func=cmd_demo_stac_write)

    agent = sub.add_parser("agent", help="GeoAgent commands (V0.5)")
    agent_sub = agent.add_subparsers(dest="agent_command", required=True)
    p_agent_run = agent_sub.add_parser("run", help="Plan and execute a capability-based goal")
    p_agent_run.add_argument("--registry", default="http://127.0.0.1:8790")
    p_agent_run.add_argument("--capability", required=True)
    p_agent_run.add_argument("--skill", help="Explicit skill name (optional)")
    p_agent_run.add_argument("--bbox", help="w,s,e,n")
    p_agent_run.add_argument("--crs", default="EPSG:4326")
    p_agent_run.add_argument("--window", action="append", help="START/END (repeatable)")
    p_agent_run.add_argument("--bands", help="Comma-separated required bands")
    p_agent_run.add_argument("--param", action="append", help="key=value (repeatable)")
    p_agent_run.add_argument("--label", default="")
    p_agent_run.add_argument("--timeout", type=float, default=30.0)
    p_agent_run.set_defaults(func=cmd_agent_run)

    p_agent_ask = agent_sub.add_parser(
        "ask",
        help="Translate a natural-language goal with an LLM, then plan+execute (V1.0)",
    )
    p_agent_ask.add_argument("goal_text", help="Natural-language goal")
    p_agent_ask.add_argument("--registry", default="http://127.0.0.1:8790")
    p_agent_ask.add_argument("--llm-base-url", default="https://api.openai.com/v1")
    p_agent_ask.add_argument(
        "--llm-api-key",
        default=None,
        help="OpenAI-compatible API key (default: $GEONEXUS_LLM_API_KEY)",
    )
    p_agent_ask.add_argument("--llm-model", default="gpt-4o-mini")
    p_agent_ask.add_argument("--timeout", type=float, default=60.0)
    p_agent_ask.set_defaults(func=cmd_agent_ask)

    mcp = sub.add_parser("mcp", help="MCP bridge commands (V0.5/V1.0)")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    p_mcp_run = mcp_sub.add_parser("run", help="Run the GeoMCP-over-MCP bridge on stdio")
    p_mcp_run.add_argument("--name", default="local-node")
    p_mcp_run.add_argument("--bare", action="store_true", help="No demo assets")
    p_mcp_run.set_defaults(func=cmd_mcp_run)
    task = sub.add_parser(
        "task",
        help="GeoTask 运维：查看任务与事件、重启对账",
        description=(
            "GeoTask 运维命令。刻意**不提供**提交与取消：取消是协作式的，"
            "只有拥有任务的进程在步骤边界检查标志才会生效，另一个进程改状态文件"
            "看到的是快照、置了标志也没人读。提交/取消走拥有任务的入口"
            "（HTTP API 或 agent），CLI 负责事后核查与对账。"
        ),
    )
    task_sub = task.add_subparsers(dest="task_command", required=True)
    p_task_list = task_sub.add_parser("list", help="列出任务")
    p_task_list.add_argument(
        "--state", default="geotask.json", help="状态文件（JsonTaskStore 写的那个）"
    )
    p_task_list.add_argument("--limit", type=int, default=50, help="最多列多少条")
    p_task_list.add_argument("--json", action="store_true", help="输出 JSON")
    p_task_list.set_defaults(func=cmd_task_list)

    p_task_show = task_sub.add_parser("show", help="查看单个任务")
    p_task_show.add_argument("task_id")
    p_task_show.add_argument("--state", default="geotask.json")
    p_task_show.add_argument("--json", action="store_true", help="输出 JSON")
    p_task_show.set_defaults(func=cmd_task_show)

    p_task_events = task_sub.add_parser("events", help="回放任务事件（seq > since，无重复无空洞）")
    p_task_events.add_argument("task_id")
    p_task_events.add_argument("--state", default="geotask.json")
    p_task_events.add_argument(
        "--since", type=int, default=0, help="只回放 seq 大于该值的事件（客户端重连时用）"
    )
    p_task_events.add_argument("--json", action="store_true", help="输出 JSON")
    p_task_events.set_defaults(func=cmd_task_events)

    p_task_reconcile = task_sub.add_parser(
        "reconcile", help="重启对账：把无执行者的 running 任务判失败或退回队列"
    )
    p_task_reconcile.add_argument("--state", default="geotask.json")
    p_task_reconcile.add_argument(
        "--now", type=float, default=None, help="用这个时间戳（默认现在）判断租约是否过期"
    )
    p_task_reconcile.add_argument("--json", action="store_true", help="输出 JSON")
    p_task_reconcile.set_defaults(func=cmd_task_reconcile)

    p_mcp_serve = mcp_sub.add_parser("serve", help="Run the MCP bridge over Streamable HTTP (V1.0)")
    p_mcp_serve.add_argument("--host", default="127.0.0.1")
    p_mcp_serve.add_argument("--port", type=int, default=9000)
    p_mcp_serve.add_argument("--path", default="/mcp")
    p_mcp_serve.add_argument("--name", default="local-node")
    p_mcp_serve.add_argument("--bare", action="store_true", help="No demo assets")
    _add_node_auth_args(p_mcp_serve)
    p_mcp_serve.set_defaults(func=cmd_mcp_serve)
    p_mcp_import = mcp_sub.add_parser(
        "import",
        help="Import tools from an external MCP server as GeoSkills (V1.1)",
    )
    p_mcp_import.add_argument(
        "--http", default=None, help="Streamable HTTP endpoint URL of the MCP server"
    )
    p_mcp_import.add_argument("command", nargs="?", default=None, help="stdio: executable")
    p_mcp_import.add_argument("args", nargs="*", help="stdio: command-line arguments")
    p_mcp_import.add_argument("--name", default=None, help="Source name (default: derived)")
    p_mcp_import.add_argument("--node-name", default="mcp-import-node")
    p_mcp_import.add_argument("--prefix", default="mcp-", help="Skill name prefix")
    p_mcp_import.add_argument(
        "--list-only", action="store_true", help="List imported skills without a node"
    )
    p_mcp_import.set_defaults(func=cmd_mcp_import)

    p_init = sub.add_parser("init", help="Scaffold a new GeoNexus project")
    p_init.add_argument("project", help="Project directory to create")
    p_init.set_defaults(func=cmd_init)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "verbose", False):
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.WARNING)
    func = getattr(args, "func", None)
    if func is None:  # pragma: no cover - argparse handles this
        parser.print_help()
        return 2
    return func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
