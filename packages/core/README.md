<!--
Part of the **GeoNexus-SDK monorepo**; distribution `geonexus-core`, import name
`geonexus_core`. The full SDK (`geonexus-sdk`, import `geonexus`) depends on this
package: the dependency goes one way, and `tests/test_layering.py` enforces it.

Both wheels are built from the same commit, so a contract change and the code
that uses it land in one commit and one release.
-->

# GeoNexus SDK for Python（内核版）

Python 内核包 `geonexus-core`，与 [GeoNexusSDK-Ts](https://github.com/muyang/GeoNexusSDK-Ts)、
[GeoNexusSDK-Rs](https://github.com/muyang/GeoNexusSDK-Rs) 三语同构。
它住在 GeoNexus-SDK 单仓的 `packages/core/` 下，与完整版共享同一个提交与版本号。

只保留“认识卡片与协议”的那几层：其余（节点运行时、适配器、任务图、CLI）
留在完整版 `geonexus-sdk` 里。

## 覆盖范围

| 模块 | 职责 | 对应 TypeScript / Rust |
|---|---|---|
| `geonexus_core.geocard` | 模型、schema 校验、构建器、加载器 | `@geonexus/core` 的 `geocard` / `geonexus_core::geocard` |
| `geonexus_core.geomcp` | JSON-RPC 信封、方法表、错误码、客户端 | `geomcp` |
| `geonexus_core.registry` | 注册、检索、审核、节点发现 | `registry` |
| `geonexus_core.planning` | 规划契约：能力角色、`TaskSpec` | `planning` |
| `geonexus_core.agent_contracts` | 委派契约：profile / task / result | `agent` |

**不包含**：GeoNode 运行时、GeoMCP/Registry 服务端、OGE/STAC/OGC 适配器、
任务图状态机、配方执行、准入与修复工具、CLI。这些要么需要 HTTP 服务与
数据库，要么是 Python 生态专属，硬塞进内核只会让三语 SDK 行为分叉。

## 安装

```bash
pip install geonexus-core
python -c "import geonexus_core; print(geonexus_core.__version__)"
```

在单仓内开发：

```bash
pip install -e packages/core
pip install -e ".[dev]"        # 完整版；它会装上内核
pytest packages/core/tests
```

本仓库内开发：

```bash
pip install -e ".[dev]"
pytest -q                            # 38 项
```

> **可与完整版共存**：导入名是 `geonexus_core`，完整版是 `geonexus`，两者
> 可以装进同一个环境而不冲突。三语 SDK 的导入名统一带 `_core` / `core` 后缀：
> Python `geonexus_core`、Rust `geonexus_core`、TypeScript `@geonexus/core`。

可选依赖 `[crs]` 安装 `pyproj`：仅在比较 CRS 标识符时启用，缺失时退化为
规范化字符串比较，不会失败。

## 快速开始

```python
from geonexus_core.geocard import GeoCardBuilder, validate_card_schema

card = (
    GeoCardBuilder("demo.lst", "data", "Land surface temperature", "Monthly composite.")
    .spatial(bbox=[100, 20, 120, 40], crs="EPSG:4326")
    .capability("zonal_statistics", "Sum raster values inside polygons")
    .build()
)
report = validate_card_schema(card.to_dict())
assert report.valid, report.errors
```

```python
from geonexus_core.geomcp import GeoMCPClient

with GeoMCPClient("http://node.example:9842", api_key=key) as node:
    print(node.capabilities())
    rows = node.execute(skill="zonal_statistics", params={"zones": "..."})
```

## GeoCard 1.1

`geocard_version` 接受 `0.1` / `1.0` / `1.1`。1.1 增加了 ISO 19115-1 **剖面**
模块（`spatial.vertical`、`bands[].semantics`、`citation`、`topic_categories`、
`extensions` 等），**全部可选**：`required` 仍只有
`geocard_version`、`id`、`type`、`name`、`description`，1.0 卡片依旧合法。

需要说清楚的是：这是**剖面**，不是“实现整个 ISO 19115-1”。上游 `iso19115.py`
的 CROSSWALK 有 45 条字段映射，没有对应字段的 ISO 元素不臆造。

## 错误码分两段

负数 = JSON-RPC 2.0 保留码（不可自造）；`2xxx` = GeoNexus 应用码
（`2000` 合约不满足 … `2009` 联邦不可解析，`2010`–`2013` 为配额、鉴权、
幂等冲突、调用挂起）。测试会断言两段不相交——混淆会让客户端无法区分
“协议层失败”与“业务拒绝”，重试策略随之出错。

## 与完整版的关系

| | 本仓库（内核） | 完整版 `geonexus-sdk` |
|---|---|---|
| 导入名 | `geonexus_core` | `geonexus` |
| 依赖 | pydantic / jsonschema / PyYAML / httpx | 另加 fastapi、uvicorn、pyproj 等 |
| 能做的 | 建卡、校验、调节点、查注册中心、规划契约 | 上述 + 起节点、跑适配器、执行任务图 |
| 适用 | 客户端、CI 校验、跨语言对齐 | 服务端、数据流水线、案例 |

三语 SDK 的同步规则：`schemas/geocard.schema.json` 与另外两版逐字节一致
（`contracts/` 的共享样本留在完整版与 TS 仓库，本内核的测试自带夹具，不依赖它们）；
行为差异写进各自 README 的“已知差异”，不靠口头约定。

## 测试

```bash
pytest -q
```

38 项，覆盖：schema 校验（含 1.1 的 `$ref` 段）、构建器与加载器、
GeoMCP 信封与错误码分段、清单摘要头、注册中心请求映射与错误、
规划与委派契约的校验分支。全部用 `httpx.MockTransport`，不触网。

## 导航

- 完整版 SDK：[muyang/GeoNexus-SDK](https://github.com/muyang/GeoNexus-SDK)（本仓库根目录）
- TypeScript：[muyang/GeoNexusSDK-Ts](https://github.com/muyang/GeoNexusSDK-Ts)
- Rust：[muyang/GeoNexusSDK-Rs](https://github.com/muyang/GeoNexusSDK-Rs)