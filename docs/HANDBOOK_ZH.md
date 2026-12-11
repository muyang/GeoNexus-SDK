# GeoNexus SDK 手册

*SDK v1.1.4 · 2026-12-09 · [English](HANDBOOK.md)*

## 关于本手册

本手册带你从零搭建一个可用的 GeoNode。先讲清 GeoNexus 是什么，再演示如何把本地数据、模型、算子和智能体封装为 GeoCard，运行自动化检查，并把节点接入 Platform 或 GeoHarness。

| 你是…… | 建议阅读 |
| --- | --- |
| 初次接触 GeoNexus | 核心概念、各部分如何协作 |
| 有数据、模型或算力想贡献的人 | 安装、构建 GeoNode、转换为 GeoCard、自动化评估与审核 |
| 准备上线的节点运营者 | 广播节点、接入 Platform 与 GeoHarness、安全与运维清单 |

**覆盖版本：** GeoNexus SDK **v1.1.4**（当前正式版，需 Python 3.10 及以上）。仍在未发布 v1.2.0 分支上的功能标注为 *v1.2.0 预览*，生产环境暂勿依赖。

**约定：** 命令行示例以 macOS / Linux 为准；`<尖括号>` 内为你自行填写的值。本手册的任何步骤都不需要把密钥写进会提交到仓库的文件。

## 核心概念

GeoNexus 是一个联邦式网络：**数据留在所有者手里，计算移动到数据所在处。** 所有者运行 GeoNode，用 GeoCard 描述自己拥有的资源，并通过 GeoMCP 执行请求。Platform 负责审核和编目这些卡片；GeoHarness 等客户端负责发现和调用。

**GeoNexus** 指整个开放、联邦式的地理空间基础设施。它不是中心化数据仓库，也不是完整的 GIS。没有全球统一存档：每个节点保管自己的数据，决定谁可以使用，只返回结果。这一设计原则称为 CAFE：*把计算移到数据旁边*。

**GeoCard** 是一项资源的机器可读“身份证”。它说明资源是什么、能做什么，以及请求在运行前必须满足哪些条件。每张卡有五个必填字段（`geocard_version`、`id`、`type`、`name`、`description`），类型为以下七种之一：

| 卡片类型 | 描述对象 | 示例 |
| --- | --- | --- |
| `data` | 数据集或数据表 | 作物产量 CSV、行政区 GeoJSON |
| `skill` | 算子：对调用方输入进行计算的函数 | NDVI、统计检验 |
| `model` | 声明了输入、输出和算力需求的训练模型或物理模型 | 部署在 HTTP 服务后的预报模型 |
| `agent` | AI 智能体或助手能力 | 规划智能体 |
| `workflow` | 多步方法 | 把模型和算子串起来的 Recipe |
| `knowledge` | 参考知识 | 方法说明、术语表 |
| `compute` | 节点提供的 CPU、内存或 GPU 容量 | 8 核、32 GB |

卡片还携带契约：输入输出 JSON Schema、空间范围与坐标系、时间范围、许可证、来源和访问方式。SDK 按 `schemas/geocard.schema.json` 校验每张卡，`ContractValidator` 在计算开始前检查请求是否符合卡片契约。卡片是静态的：审核结论、探测结果和健康状态存放在独立记录中，绝不写进卡片本身。

**GeoMCP** 是节点使用的协议：基于 HTTP 的 JSON-RPC 2.0，地址为 `POST /geomcp`。核心方法有 `geo.capabilities`、`geo.describe`、`geo.execute`、`geo.health`，另有 `geo.invoke`（模型）和 `geo.plan`。适配器还能把同样的能力暴露为官方 **MCP**（Model Context Protocol）工具，普通 AI 助手也能直接调用节点。

**GeoNode** 是一个运行中的节点：所有者资源存放和执行的主权边界。它包含卡片注册表和算子注册表，提供 GeoMCP 服务，在本地执行请求，并响应 `GET /health`。节点可以提供**存储**（data 卡）、**算子与模型**（skill、model 卡）以及**算力**（compute 卡）。

**资源清单与节点工厂。** 资源清单（inventory，`node-inventory/1.0`）明确列出节点提供的资源，以及每项资源绑定到哪个文件、函数或服务。节点工厂（`geonexus.node_factory`，命令行 `geonode-factory`）把清单转换为 GeoCard 和可运行的 GeoNode。

**Recipe（配方）** 是可复用、带版本的方法：`recipe://<命名空间>/<名称>@<语义化版本>`。它的各个步骤按顺序调用卡片并传递结果（`step://s1/forecasts`）。卡片说明“是什么”，配方说明“怎么运行”。

**注册中心、准入与就绪度。** 节点向注册中心广播 **NodeAnnouncement**（卡片与契约、修订号和租约）。SDK 用 **readiness-v2** 为节点和每项资源评级：A 到 D，或 `not_ready`。独立探测器对节点进行探测，管理员分别批准节点和每项资源。高分本身不会自动批准任何东西。

**Platform** 是 GeoNexus 网页平台：基于 Java（RuoYi）的后端，提供真实账号、组织、审批界面、探测任务、预算和共享 GeoCard 目录。它承载 SDK 定义的治理协议。

**GeoHarness** 是桌面端 AI 智能体客户端。它读取 Platform 审核通过的目录，规划任务，并通过 GeoMCP 调用节点；节点凭据保存在用户的私有工作区。它自己不做任何审批。

| 术语 | 一句话说明 |
| --- | --- |
| ServiceBinding（服务绑定） | 卡片在哪里、以何种方式提供：协议、地址、工具名、所属节点、凭据引用 |
| ServiceState（服务状态） | 带时间和有效期的探测结果；过期状态不算证据 |
| Evidence（证据） | 经认证的探测器针对某一卡片版本做出的带日期观测 |
| Revision（修订号） | 节点级计数器；卡片、绑定或文件任何变化都需要新的修订号 |
| ResultManifest（结果清单） | 一次运行的记录：每一步、节点、资源版本以及输入输出摘要 |

## 各部分如何协作

```mermaid
flowchart LR
  subgraph M[在你的机器上]
    R["本地资源<br/>文件、函数、模型、算力"] --> I["资源清单<br/>提供什么、如何访问"] --> F["节点工厂<br/>生成 GeoCard 和工具"] --> N["GeoNode<br/>POST /geomcp, GET /health"]
  end
  subgraph P[在 Platform 上]
    G["注册中心<br/>状态：待审"] --> S["评级与探测<br/>就绪度 A 到 D、样例调用"] --> H["人工审核<br/>节点与每项资源分别批准"] --> C["目录<br/>已批准的卡片"]
  end
  N -- "发送公告：只发送卡片，不发送数据" --> G
  C -- "基于已批准的卡片规划" --> U["GeoHarness、Platform 工作台"]
  U -- "geo.execute（GeoMCP + X-API-Key），只返回结果" --> N
```

你的文件、代码和模型从不离开你的机器。只有 GeoCard 会发送到 Platform，在那里接受评级、探测和审核。GeoHarness 和 Platform 工作台基于已批准的目录规划任务，然后直接调用你的节点：计算在数据所在的地方运行，只有结果被传回。

本手册其余部分按这条路径展开：

1. 在资源清单中描述你的资源（“构建 GeoNode”）。
2. 让工厂生成 GeoCard 并提供服务（“转换为 GeoCard”）。
3. 自动检查并为审核做准备（“自动化评估与审核”）。
4. 向注册中心发送节点公告（“广播节点与能力”）。
5. 让节点可被访问，并允许调用方接入（“接入 Platform 与 GeoHarness”）。

## 安装 SDK

从 GitHub 把 SDK v1.1.4 安装到独立的虚拟环境中；如需运行节点，请加上 `server` 和 `mcp` 扩展。本版本未发布到 PyPI。

**前置条件：** Python 3.10 及以上（推荐 3.12）、`git`，以及你自己的数据和模型所需的库。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
# 轻量核心：GeoCard Schema、校验、登记
pip install 'git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
# 通过 HTTP 和官方 MCP 运行节点
pip install 'geonexus-sdk[server,mcp] @ git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
```

| 扩展 | 增加的依赖 | 用途 |
| --- | --- | --- |
| *（无）* | Pydantic、JSON Schema、YAML | 编写和校验 GeoCard 与资源清单 |
| `server` | FastAPI、Uvicorn、httpx、JWT | 以 GeoMCP HTTP 方式提供节点服务 |
| `mcp` | 官方 MCP 库 | 以 MCP 工具方式提供节点服务 |
| `http` | httpx | 从 Python 调用节点 |
| `geo` | numpy、rasterio、shapely、pyproj | 运行内置的栅格与矢量算子 |
| `all` | 以上全部 | 运行 SDK 演示 |

安装后可使用以下命令：

| 命令 | 用途 |
| --- | --- |
| `geonode-factory` | 扫描目录、生成卡片、离线检查就绪度、启动节点 |
| `geonode-admission` | 运行参考准入与评级服务 |
| `geonode-repair` | 把评级结论转换为整改任务 |
| `georegister` | 把外部元数据（STAC、OGC、OpenAPI、MCP）导入为卡片草稿并提交 |
| `geonode-ops`、`geonode-quota` | 所有者侧运维：租约、配额、用量 |
| `geonexus` | 通用命令行：校验卡片、运行演示、运行注册中心 |

用自带演示检查安装是否成功。它会启动两个回环地址上的节点，跨节点运行三步链路，并走完整个审核流程：

```sh
python examples/resource_node_demo.py --output /tmp/geonexus-demo   # 在仓库克隆目录中运行
```

## 构建提供算力与存储的 GeoNode

GeoNode 由一个文件构建：资源清单（inventory）。你在其中声明节点及其资源，节点工厂把它们转换为卡片，一条命令即可提供服务。最快的起步方式是让工厂替你扫描一个数据目录。

### 第 1 步：扫描目录，生成节点草稿

```sh
geonode-factory init ./my-data \
  --node-id my-institute-node --name "My Institute Node" \
  --operator "My Institute" --endpoint http://127.0.0.1:9841 \
  --include-local-compute --output ./my-node
```

`init` 查找 `.geojson` 和 `.csv` 文件（最多 100 个，跳过符号链接），为本机添加一张算力卡，并在 `./my-node`（此目录必须尚不存在）中写入三个文件：

| 文件 | 内容 |
| --- | --- |
| `inventory.json` | 节点和资源声明，之后都编辑这个文件 |
| `readiness-gaps.json` | 仍缺少的信息：许可证、发布版本、来源 |
| `README.md` | 如何检查和启动该节点 |

### 第 2 步：补全节点声明

打开 `inventory.json`。`node` 块标识节点；顶层字段设定节点的限制。

| 字段 | 含义 | 默认值与上限 |
| --- | --- | --- |
| `node.node_id` | 稳定标识：字母、数字、`.`、`_`、`-` | 必填 |
| `node.name`、`node.operator` | 显示名称和负责机构 | 必填 |
| `node.endpoint` | 客户端将使用的确切基础地址 | 必填；见“接入”一节 |
| `node.protocol` | `geomcp-http` 或 `mcp-http` | `geomcp-http` |
| `node.jurisdictions` | 数据可被处理的司法辖区，如 `["CN"]` | 空 |
| `node.capacity` | `cpu_cores`、`memory_gib`、`gpu_count` | CPU 和内存从本机读取；GPU 保持未知 |
| `node.provider_class` | `third_party` 或 `official` | `third_party` |
| `revision` | 整个节点的变更计数器 | 1；每次变更都要递增 |
| `resource_root` | 节点唯一允许读取文件的目录 | 必填；必须已存在 |
| `max_file_bytes` | 可提供的最大文件 | 2 MB；最多 100 MB |
| `timeout_seconds` | 单次调用时限 | 15 秒；最多 300 秒 |
| `max_concurrency` | 同时运行的调用数 | 1；最多 64 |
| `allowed_http_endpoints` | HTTP 资源可以调用的确切上游地址 | 空 |

### 第 3 步：提供存储

你在清单中列出的、位于 `resource_root` 下的每个 CSV 或 GeoJSON 文件都会成为一张带读取工具的 `data` 卡。节点会记录每个文件的 SHA-256 哈希。之后如果文件发生变化，读取会被拒绝，直到你重新构建并递增 `revision`，因此审核过的快照绝不会被悄悄替换。

超过 100 MB 的文件、栅格和数据立方体不适合此适配器。请通过 STAC 或 COG 服务提供它们，并在有栅格适配器之前用 `catalog` 适配器登记（只描述，不提供下载）。

### 第 4 步：提供算力

`--include-local-compute` 会添加一张 `compute` 卡（适配器 `local-compute`）。它报告本机的 CPU 核数和内存；GPU 数量和空闲容量在得到独立核验前保持*未知*。算力卡用于公布容量，并不允许调用方运行任意代码：算力通过你发布的算子和模型来使用。

### 第 5 步：启动节点

节点密钥是每个调用方都必须发送的口令。不要把它写进资源清单，也不要提交到 git。

```sh
export GEONEXUS_NODE_API_KEY="$(python -c 'import secrets;print(secrets.token_urlsafe(32))')"
geonode-factory serve ./my-node/inventory.json --port 9841                    # GeoMCP
geonode-factory serve ./my-node/inventory.json --protocol mcp --port 9842     # 官方 MCP，独立进程
curl http://127.0.0.1:9841/health                                             # 无需密钥
```

| 路径 | 方法 | 密钥 |
| --- | --- | --- |
| `/health` | GET | 不需要 |
| `/geomcp` | POST，JSON-RPC 2.0 | `X-API-Key` 请求头 |
| `/mcp`（MCP 进程） | POST，MCP Streamable HTTP | `X-API-Key` 请求头 |

节点默认绑定 `127.0.0.1`，只有本机可以访问。如何安全地对外开放，见“接入 Platform 与 GeoHarness”一节。

### 第 6 步（有代码时）：在 Python 中嵌入工厂

出于安全设计，`serve` 命令不会从配置文件加载 Python 代码。如果节点包含 Python 算子或模型，请写一个小的启动脚本，构建清单、注册处理函数并启动服务：

```python
import os, uvicorn
from geonexus.node_factory import FactoryNode, Inventory

inventory = Inventory.model_validate_json(open("my-node/inventory.json").read())
handlers = {"callable.skill.ndvi": ndvi_handler}      # 见下一节
node = FactoryNode(inventory, api_key=os.environ["GEONEXUS_NODE_API_KEY"], handlers=handlers)
uvicorn.run(node.create_app(), host="127.0.0.1", port=9841)   # MCP 用 create_mcp_app()
```

## 将本地数据、模型、算子和智能体转换为 GeoCard

清单中列出的每项资源都会成为一张 GeoCard。你为它选择 `kind`（它是什么）和 `adapter`（节点如何访问它）；工厂会生成卡片、JSON Schema 以及可调用工具 `resource.<resource_id>`。

| 你拥有的资源 | `kind` | `adapter` | 节点的处理方式 |
| --- | --- | --- | --- |
| 不超过 100 MB 的 CSV 或 GeoJSON 文件 | `data` | `csv`、`geojson` | 通过读取工具提供，并以 SHA-256 锁定 |
| 大型栅格、远程存档、STAC 集合 | `data` | `catalog` | 只做描述；接入服务前不可调用 |
| Python 函数（算子） | `skill` | `python` | 在节点内对调用方输入运行 |
| 在 Python 中运行的模型 | `model` | `python` | 在节点内运行 |
| 部署在 HTTP JSON 服务后的模型或算子 | `model`、`skill` | `http-json` | 把调用转发到白名单中的地址 |
| AI 智能体 | `skill` 或 `model` | `python` 或 `http-json` | 把智能体作为工具运行（见下文） |
| 本机 CPU 与内存 | `compute` | `local-compute` | 公布容量 |
| STAC Item、OGC Process、OpenAPI 操作或 MCP 工具描述 | 任意 | 先用 `catalog` | 把元数据导入为草稿，供你核对 |

### 每项资源都需要的字段

SDK 从不猜测来源信息。你留空的字段会保持*未知*，并拉低就绪度评级。

| 字段 | 填写内容 | 示例 |
| --- | --- | --- |
| `resource_id` | 节点内唯一的稳定标识 | `data.district-yields` |
| `name`、`description` | 陌生人也能看懂的说明 | `2001–2020 年各区县玉米单产` |
| `license` | SPDX 标识或使用条款 | `CC-BY-4.0` |
| `version` | 你的正式发布标识，不是随手写的日期 | `1.2.0`、DOI 版本 |
| `provider`、`source` | 提供方，以及 `https://`、`doi:` 或 `urn:` 引用 | `doi:10.5281/zenodo.123` |
| `visibility` | `public`、`restricted`、`sensitive` 或 `secret` | `restricted` |
| `publication.stage` | `draft`、`experimental`、`stable` 或 `deprecated` | `experimental` |
| `metadata` | 其他 GeoCard 字段：`spatial`、`temporal`、`bands`、`tags` | 见下文 |

`metadata` 不能覆盖身份、访问、许可证或来源字段；这些请使用上表中的显式字段。

### 数据

```json
{
  "resource_id": "data.district-yields",
  "kind": "data", "adapter": "csv", "path": "yields/district_yields.csv",
  "name": "District maize yields 2001-2020",
  "description": "Annual maize yield (t/ha) per district, from national statistics",
  "license": "CC-BY-4.0", "version": "1.0.0",
  "provider": "My Institute", "source": "https://example.org/yields",
  "visibility": "restricted",
  "metadata": {
    "spatial": {"bbox": [97.3, 18.1, 135.1, 53.6], "crs": "EPSG:4326"},
    "temporal": {"start": "2001-01-01T00:00:00Z", "end": "2020-12-31T23:59:59Z", "interval": "P1Y"},
    "tags": ["agriculture", "yield"]
  }
}
```

CSV 的值以字符串形式返回。请在描述中，或在 `metadata` 的 `columns` 说明里，写明每一列的含义和单位。

### 算子与进程内模型（Python）

`callable_resource` 封装一个已有的、带类型注解的函数。它根据函数签名生成输入 Schema，并返回 `{"result": <返回值>}`。

```python
from geonexus.node_factory import callable_resource

def ndvi(red: list[float], nir: list[float]) -> list[float]:
    """Normalised difference vegetation index per pixel."""
    return [(n - r) / (n + r) if n + r else 0.0 for r, n in zip(red, nir)]

spec, handlers = callable_resource(
    ndvi, "skill.ndvi", kind="skill",
    license="Apache-2.0", version="1.0.0",
    provider="My Institute", source="https://github.com/my-institute/ndvi",
)
# 把 spec 加入 inventory.resources；把 handlers 传给 FactoryNode(..., handlers=handlers)
```

支持的类型注解有 `str`、`int`、`float`、`bool`、`dict`、`list`、`list[T]`、`dict[str, T]`、联合类型、`Literal` 和 `None`。更复杂的情况（带单位的数组、有含义的枚举、取值范围）请自行传入 `input_schema=` 和 `output_schema=`，两者都必须是 object 类型的 JSON Schema。如需手写处理函数，按资源 `handler` 字段中的名称注册 `handler(params: dict, context) -> dict`。

节点会为处理函数的代码生成指纹。节点运行期间如果代码发生变化，调用会被拒绝，直到你重新构建并递增 `revision`。

### 部署在 HTTP 服务后的模型

让模型留在原来运行的地方（GPU 服务器、容器），由节点把调用转发过去。

```json
{
  "allowed_http_endpoints": ["https://models.example.org/flood/v2/predict"],
  "resources": [{
    "resource_id": "model.flood-depth", "kind": "model", "adapter": "http-json",
    "endpoint": "https://models.example.org/flood/v2/predict",
    "credential_ref": "flood-upstream",
    "input_schema":  {"type": "object", "required": ["bbox"], "properties": {"bbox": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}}},
    "output_schema": {"type": "object", "required": ["max_depth_m"], "properties": {"max_depth_m": {"type": "number", "minimum": 0}}},
    "name": "Flood depth model v2", "description": "...", "license": "...", "version": "2.0.0"
  }]
}
```

节点把调用方的 JSON 以 POST 方式发送到这个确切地址，并按 `output_schema` 校验返回结果。它不跟随重定向，执行超时和字节上限，并以 `X-API-Key` 发送上游密钥。密钥在启动时解析：`FactoryNode(..., credentials=lambda ref: os.environ.get("UPSTREAM_KEY") if ref == "flood-upstream" else None)`。绝不要把密钥写进清单。

### 智能体

v1.1.4 的工厂没有单独的智能体适配器。请把智能体发布为 `skill`（对调用方输入做变换）或 `model`（产出预测或方案）：在节点内运行用 `python`，作为服务运行用 `http-json`。以下三条规则让智能体可以被审核：

- 给出严格的输入和输出 Schema，让调用方和探测器知道什么样的回答是有效的。
- 在 `description` 或 `metadata` 中写明底层模型及其版本，并固定版本。
- 提供一个输出可被核对的样例输入，因为探测器是用样例来验证的。

智能体的 `SKILL.md` 或提示词文件只是指导文字，不是 GeoCard skill，也不会在节点上授予任何权限。

### 已有元数据（STAC、OGC、OpenAPI、MCP）

如果资源已经在别处有描述，直接导入，不必重新录入：

```sh
georegister inspect stac-item.json --kind data
georegister init process.json --kind operator --node http://127.0.0.1:9841 --out draft.json
```

在 Python 中，`resource_from_metadata(kind, metadata)` 返回一个 `catalog` 类型的 ResourceSpec。导入结果是草稿：确认端点、契约和许可证后，再把适配器改为 `http-json`，资源才可调用。

### Recipe：把卡片串成方法

Recipe 把多张卡片组合成可复用的工作流。步骤用 `step://<步骤>/<输出>` 引用前序输出，用 `${params.<名称>}` 引用配方参数。

```yaml
recipe_version: "1.0"
id: recipe://my-institute/flood-exposure@1.0.0
name: Flood exposure in an area
params:
  - {name: bbox, type: array, required: true, target: s1.params.bbox}
requires: [data.district-population, model.flood-depth]
steps:
  - {id: s1, kind: model, uses: model.flood-depth, params: {bbox: "${params.bbox}"}}
  - id: s2
    kind: skill
    uses: skill.exposed-population
    depends_on: [s1]
    inputs: {depth: step://s1/max_depth_m}
entrypoint: s1
```

### 查看卡片

运行 `geonode-factory inspect inventory.json --output ./inspection`。其中的 `announcement.json` 包含节点将要发布的每张卡片的原样内容；运行中的节点通过 `geo.describe` 返回同样的卡片。

## 自动化评估与审核

每个节点在被使用之前都要通过三道关：自动评级、独立探测和人工审核。前两道是自动化的，你可以在提交前自己先跑一遍。只有第三道才会批准任何东西。

| 关卡 | 执行者 | 检查内容 | 结果 |
| --- | --- | --- | --- |
| 1. 就绪度评级 | SDK，离线运行 | 声明：许可证、发布版本、来源、契约、成熟度 | A–D 等级或 `not_ready`，附阻断项和修复建议 |
| 2. 独立探测 | 不是你本人的探测员账号 | 运行中的节点：健康状态、卡片与声明一致、样例调用满足契约 | 每项资源一份带日期的证据 |
| 3. 人工审核 | Platform 管理员 | 以上全部，再加人工判断 | 节点和每项资源分别批准或驳回 |

### 第 1 关：就绪度评级

```sh
geonode-factory inspect ./my-node/inventory.json --output ./inspection
```

该命令离线运行：不访问网络、不执行任何资源、不做任何批准。它会写出 `announcement.json`（卡片）、`assessment.json`（评级）和 `remediation/`（待修复任务清单）。

每项资源按五个维度打分，满分 100。缺失的证据计零分，因此信息稀少的声明不可能得高分。

| 维度 | 权重 | 拿满分的条件 |
| --- | --: | --- |
| 元数据完整度 | 25 | 描述、许可证、提供方、来源、版本；数据资源还需坐标系、范围、时间和访问方式 |
| 来源证据 | 20 | 来源经过独立核验（只声明来源得 100 分中的 40 分） |
| 发布成熟度 | 15 | 阶段为 `stable`，并有文档和可复现示例 |
| 接口契约 | 25 | 合法的 JSON Schema 输入输出，或已声明的数据访问方式 |
| 可复现证据 | 15 | 经认证的探测员独立重放通过 |

等级：**A** ≥ 85，**B** ≥ 70，**C** ≥ 50，其余为 **D**。只要存在硬性阻断项，无论分数多少，资源都标为 `not_ready`。在 readiness-v2 下，阻断项包括：没有许可证、没有发布版本（自动生成的 `snapshot-` 版本不算）、没有提供方或来源、执行 Schema 不合法，以及（开启 `require_execution_verified` 时）没有通过的独立执行探测。

节点本身按声明完整度（20%）、算力证据（25%）、可达性（25%）和契约完整的资源占比（30%）评分。科学正确性单独报告为通过、失败或未知；在领域专家核查之前一直保持未知。

### 第 2 关：独立探测

探测员用你提供的样例输入调用运行中的节点。对每项资源，探测会检查线上卡片和 Schema 是否与声明一致，以及输出是否满足契约。你可以用 Platform 使用的同一套类在本地预演：

```python
import httpx
from geonexus.admission import AdmissionService, Principal, RatingPolicy
from geonexus.geomcp import GeoMCPClient
from geonexus.node_factory.verification import NodeVerifier

owner = Principal(subject="node-provider", scopes={"nodes:submit"})
inspector = Principal(subject="rehearsal-inspector", scopes={"nodes:review", "observations:write"})
policy = RatingPolicy(version="readiness-v2", require_execution_verified=True,
                      trusted_issuers={inspector.subject})
service = AdmissionService("selfcheck.sqlite3", policy)
service.submit(node.announcement(), owner)        # node = 你正在运行的 FactoryNode

def client(n):
    return GeoMCPClient(n.endpoint, api_key=key,
                        client=httpx.Client(base_url=n.endpoint, timeout=120, trust_env=False))

samples = {"data.district-yields": {}, "skill.ndvi": {"red": [0.1], "nir": [0.5]}}
proof = NodeVerifier(service, inspector, client, max_probes=20).run(
    "my-institute-node", samples, authorized=True)
print(proof["health"]["outcome"], {r: p["passed"] for r, p in proof["probes"].items()})
```

请为每个可调用资源准备一个样例输入；没有样例的资源会保持*未测*。探测通过只证明这个样例跑通并满足契约，不能证明方法对所有输入都科学正确。由于 HTTP 模型每次调用可能产生费用，每次运行最多 100 次探测。

### 第 3 关：人工审核

Platform 管理员会看到评级、证据和原始声明，然后分别批准节点和每项资源。规则是固定的：

- 你不能批准自己的节点或资源，即使你的账号拥有审核权限。
- 批准节点不等于批准其中的资源。
- 高分不会自动批准任何东西，低分也不会自动驳回任何东西。
- 新的 `revision` 会使旧的批准和证据失效；新版本需要重新审核。
- `restricted`、`sensitive` 和 `secret` 资源在批准后仍然不公开。

### 根据审核结果整改

按 `remediation/` 中的任务逐项处理，然后重新过关：

1. 在 `inventory.json` 中补全缺失字段，或修复 Schema、处理函数。
2. 递增 `revision`，重新构建并重启。
3. 再次运行 `geonode-factory inspect` 并对比结果。
4. 请探测员重新探测；审核人只依据新的证据关闭问题。

如需根据真实样例起草契约，`geonode-repair draft <snapshot> --tool <tool> --input-sample in.json --output-sample out.json --output draft.json` 会给出 Schema 草案，`geonode-repair check` 则用它校验样例。两者都只读取本地文件，不会替你修改或批准任何东西。

## 广播节点与能力

广播是指把节点的一份确认过的快照（NodeAnnouncement）发送给注册中心，并通过续租让它保持有效。注册中心返回一张*待审*回执；只有通过上一节所述的审核之后，节点才能被发现。

**会离开本机的内容：** 节点身份、卡片、Schema、版本、可见性，以及它们的摘要。**绝不会离开本机的内容：** 数据文件、模型权重、源代码和任何密钥。

### 广播前检查

- [ ] `node.endpoint` 是 Platform 和 GeoHarness 实际会调用的地址（见下一节）。
- [ ] 每项资源都有 `license`、`version`、`provider` 和 `source`，否则你接受它被评为 `not_ready`。
- [ ] 每项资源的 `visibility` 和 `publication.stage` 都是有意设置的。
- [ ] 第 1 关中没有你自己能修复却未修复的阻断项，本地探测预演全部通过。
- [ ] 你已从 Platform 管理员处拿到注册中心地址和提交密钥。

### 发送公告

在运行节点的程序中执行（密钥来自你的密钥管理处，绝不来自仓库里的文件）：

```python
announcement = node.announcement(ttl_seconds=3600)          # 租约一小时
receipt = node.node.announce(registry_url, announcement, api_key=registry_key)
print(receipt)                                                # 待审回执，不是上线许可
```

也可以用命令行，提交 `geonode-factory inspect` 生成的 `announcement.json`（请重新生成，因为租约从写出时开始计算）：

```sh
export GEONEXUS_ADMISSION_API_KEY=<Platform 给你的提交密钥>
geonode-admission submit ./inspection/announcement.json --registry <注册中心地址>
```

### 保持租约有效

公告在租约结束时过期，过期的节点会从目录和任务规划中消失。请在过期前重新发送同一份公告（`revision` 不变）：只有时间戳会变化，因此已有的批准仍然有效。SDK 不会为此启动后台线程，请自行调度（cron、systemd timer 或 launchd），例如租约一小时时每 30 分钟发送一次。

### 变更、暂停或撤回

| 你想要 | 操作 | 效果 |
| --- | --- | --- |
| 修改卡片、绑定、文件或版本 | 递增 `revision`，重新构建、重启并发送公告 | 旧的批准和证据不再适用；新修订需重新审核 |
| 暂停维护 | 停止续租 | 租约到期，节点退出任务规划；恢复续租即可带着原有批准回来 |
| 永久撤回 | 停止续租，并请管理员撤回 | 撤回记录会同步到订阅的注册中心 |

未递增 `revision` 就修改内容会被拒绝，因此审核过的节点不可能被悄悄改变。

### 只登记单张卡片

如果只想登记一项在别处提供服务的资源（例如已有的 OGC 服务），向卡片注册中心提交卡片草稿：

```sh
export GEONEXUS_REGISTRY_API_KEY=<提交密钥>
georegister validate draft.json
georegister probe draft.json          # 只检查可达性
georegister submit draft.json --registry <注册中心地址>
```

无论草稿自己声称什么状态，提交后总是从*待审*开始。

## 接入 Platform 与 GeoHarness

Platform 和 GeoHarness 访问节点的方式只有一种：向 `<endpoint>/geomcp` 发送 HTTP POST，并在 `X-API-Key` 请求头中携带节点密钥。因此接入只需要三样东西：一个它们能访问到的地址、`node.endpoint` 中填写的正是这个地址，以及它们手里的密钥。

### 规则一：endpoint 必须是真实地址

每张卡片都把 `<node.endpoint>/geomcp` 写作访问地址，探测器也会比对它实际调用的地址与节点声明的地址。如果节点声明的是 `http://127.0.0.1:9841`，而 GeoHarness 调用的是 `http://10.0.0.5:9841`，验证就会失败。地址一旦变化，就要更新 `node.endpoint`、递增 `revision`、重新构建并重新发送公告。

### 规则二：选择节点的可达方式

| 调用方在哪里 | 方案 | `node.endpoint` 示例 | 启动参数 |
| --- | --- | --- | --- |
| 同一台电脑（测试） | 回环地址 | `http://127.0.0.1:9841` | `--host 127.0.0.1`（默认） |
| 同一办公室或家庭网络 | 本机局域网地址 | `http://192.168.1.20:9841` | `--host 192.168.1.20` |
| 任意网络，私有访问（远程 GeoHarness 推荐） | 私有虚拟组网：Tailscale、WireGuard 或公司 VPN | `http://100.64.10.20:9841` | `--host 100.64.10.20` |
| 公网 | 反向代理后的 HTTPS，配 TLS 和身份网关 | `https://node.my-institute.org` | `--host 127.0.0.1`，由代理转发 |
| 团队生产环境 | 团队容器集群部署 | 集群服务地址 | 按部署清单 |

只绑定你需要的那一个网卡地址，除非前面有防火墙，否则不要绑定 `0.0.0.0`：除 `/health` 外每个调用都受密钥保护，但开放的入口越少越好。明文 HTTP 只适用于回环地址、可信局域网或加密的虚拟组网。

### 完整示例：让远程 GeoHarness 访问笔记本上的节点

两台机器登录同一个私有虚拟组网（本例为 Tailscale），节点所在机器会得到一个稳定的私有地址，例如 `100.64.10.20`。

1. 在节点机器上设置 `"endpoint": "http://100.64.10.20:9841"`，递增 `revision` 并重新构建。
2. 把密钥放在项目目录之外，并且只有你自己可读：

   ```sh
   mkdir -p ~/.config/geonexus && chmod 700 ~/.config/geonexus
   (umask 077; python -c 'import secrets;print(secrets.token_urlsafe(32))' > ~/.config/geonexus/my-node.key)
   ```
3. 只在这个地址上启动节点：

   ```sh
   GEONEXUS_NODE_API_KEY="$(cat ~/.config/geonexus/my-node.key)" \
     geonode-factory serve ./my-node/inventory.json --host 100.64.10.20 --port 9841
   ```
4. 在 GeoHarness 所在机器上检查：

   ```sh
   curl http://100.64.10.20:9841/health                       # 应返回 {"status":"ok", ...}
   curl -s -X POST http://100.64.10.20:9841/geomcp \
     -H "X-API-Key: <节点密钥>" -H 'content-type: application/json' \
     -d '{"jsonrpc":"2.0","id":1,"method":"geo.capabilities","params":{}}'
   ```

   返回 401 说明密钥错误或缺失；超时说明地址或防火墙有问题。
5. 在 GeoHarness 中把节点添加为原生 GeoMCP 数据源，URL 填 `http://100.64.10.20:9841/geomcp`，凭据填节点密钥。GeoHarness 把密钥保存在账号的私有工作区，并以 `X-API-Key` 发送。

如需在注销或重启后节点仍保持运行，请用服务管理器（macOS 用 launchd，Linux 用 systemd）而不是终端来运行第 3 步。

### 通过 Platform 接入

如果希望节点被其他人发现，Platform 是正门：

1. 向 Platform 的注册中心发送节点公告（见上一节）。
2. 管理员进行审核；独立探测会调用你的 endpoint，因此 Platform 的探测主机必须能访问到它。
3. 节点及其资源获批后，会出现在共享 GeoCard 目录中。Platform 工作台和 GeoHarness 都基于这个目录规划任务。
4. 每次调用在运行时都会再次检查：批准状态、当前修订、租约、用户访问权限、预算、主权以及任务契约。未知永远不等于允许。
5. 用量计入节点自己的配额。原生 GeoMCP 节点会报告配额；仅支持 MCP 的节点显示为*不支持*。

### 自己调用节点

| 方法 | 用途 | `params` 示例 |
| --- | --- | --- |
| `geo.health` | 是否在线？ | `{}` |
| `geo.capabilities` | 提供哪些工具和卡片？ | `{}` |
| `geo.describe` | 完整卡片与 Schema | `{"geocards": ["data.district-yields"]}` |
| `geo.execute` | 运行一个工具 | `{"skill": "resource.skill.ndvi", "params": {"red": [0.1], "nir": [0.5]}}` |

错误以 JSON-RPC 错误返回（例如 2002 表示卡片不存在，2004 表示参数无效），绝不会以“成功结果加错误状态”的形式返回。MCP 客户端使用独立的 MCP 进程，地址为 `<主机>:<MCP 端口>/mcp`，提供 `geo_capabilities`、`geo_describe`、`geo_execute`、`geo_invoke`、`geo_plan` 和 `geo_health` 工具，使用同样的 `X-API-Key` 请求头。

## 安全与运维检查清单

节点离开你自己的机器之前请逐项检查；每次更换地址或修订之后再检查一遍。

**密钥**

- [ ] 节点密钥是随机生成的（至少 32 个字符），保存在环境变量或密钥管理服务中，绝不写进资源清单、卡片或 git。
- [ ] 每个上游 HTTP 服务使用独立的密钥，通过 `credential_ref` 引用，并在启动时解析。
- [ ] 你知道如何轮换密钥：更换密钥、重启节点、更新 GeoHarness 和 Platform 中的配置。

**网络**

- [ ] 节点只绑定一个具体地址，除非前面有防火墙，否则不绑定 `0.0.0.0`。
- [ ] 离开可信网络的流量必须加密：使用虚拟组网，或在带身份网关的反向代理后使用 HTTPS。
- [ ] `allowed_http_endpoints` 只列出确切的上游地址。

**节点对外暴露的内容**

- [ ] `resource_root` 是一个范围很小的目录，只包含你打算共享的内容。
- [ ] 每项资源的 `visibility` 都是有意设置的；默认的 `restricted` 连读取卡片都需要密钥。
- [ ] 各项限制与硬件匹配：`max_file_bytes`、`timeout_seconds`、`max_concurrency`。
- [ ] 如有多个租户，使用节点策略（`geonode-factory serve --node-policy node-policy.json`）为每个租户设置凭据和配额。

**代码**

- [ ] Python 处理函数是你自己审查过的代码。节点不会对其做沙箱隔离，因此不可信或资源消耗大的代码应放进容器或 HTTP 服务中运行。
- [ ] 固定依赖包和模型版本，因为代码指纹不覆盖已安装的软件包。

**运行**

- [ ] 节点由服务管理器（launchd、systemd 或集群）运行，并保留日志。
- [ ] 有任务负责续租公告，并监控 `GET /health`。
- [ ] 每次变更都递增 `revision`，并重新构建、检查和发送公告。

## 故障排查

大多数问题都会表现为一条确切的报错信息（SDK 报错为英文）。在左列中找到你遇到的那一条。

| 报错或现象 | 原因 | 解决方法 |
| --- | --- | --- |
| `Set an execution key` | 启动 `serve` 时没有节点密钥 | 在同一个终端中 `export GEONEXUS_NODE_API_KEY=...` |
| 除 `/health` 外全部返回 HTTP 401 | 请求中缺少密钥或密钥错误 | 发送 `X-API-Key: <节点密钥>`；受限节点连 `geo.describe` 都需要密钥 |
| 从另一台机器访问超时或“连接被拒绝” | 节点绑定在 `127.0.0.1`、地址错误或被防火墙拦截 | 用 `--host <可达地址>` 启动；在调用方机器上测试 `/health` |
| 手动调用正常，但探测失败 | `node.endpoint` 与调用方使用的 URL 不一致 | 使两者完全一致，递增 `revision`，重新构建 |
| `Data changed; rebuild and re-review the new snapshot` | 节点启动后提供的文件发生了变化 | 递增 `revision`，重新构建、重启并重新发送公告 |
| `Handler code changed; rebuild and re-review` | 运行期间处理函数代码发生变化 | 同上 |
| `Handler is not registered by the trusted embedding application` | 用普通 `serve` 命令启动了 `python` 资源，或处理函数名写错 | 用自己的脚本通过 `FactoryNode(..., handlers=...)` 启动 |
| `Adapter does not implement this resource kind` | `kind` 与 `adapter` 搭配错误 | 参照“转换为 GeoCard”一节中的表格 |
| `HTTP execution endpoint is not explicitly allowlisted` | `endpoint` 不在 `allowed_http_endpoints` 中 | 加入确切的 URL |
| `Runnable resources require object input and output contracts` | Schema 顶层 `type` 不是 `object` | 把值包进一个对象，例如 `{"result": ...}` |
| `Unsupported annotation; supply an explicit schema` | `callable_resource` 无法转换某个类型注解 | 传入 `input_schema=` 和 `output_schema=` |
| `Instance violates declared execution contract` | 输入或输出不符合 Schema | 修正请求、处理函数或 Schema |
| `Endpoint fragments are not supported.` | `source` 或 `endpoint` 中的 URL 包含 `#...` | 去掉 `#` 及其后的部分 |
| `Put credentials in a credential reference, not the endpoint.` | URL 中包含密钥或密码 | 使用 `credential_ref` |
| `Data exceeds configured byte budget` | 文件超过 `max_file_bytes` | 提高上限（最多 100 MB）或通过 STAC/COG 提供 |
| `Node concurrency budget exhausted` | 同时调用数超过 `max_concurrency` | 提高上限或稍后重试 |
| `Announcement TTL must be 60..86400 seconds` | 租约短于 1 分钟或长于 24 小时 | 选择范围内的 TTL |
| 所有资源都是 `not_ready` | 缺少许可证、发布版本或来源 | 在补全之前属于正常现象；参见 `readiness-gaps.json` |
