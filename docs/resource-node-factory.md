# 从已有资源到可治理、可编排的 GeoNode

发布版本：**v1.1.4**，包含在 v1.1.2 上增量实现的资源转 GeoNode 工具。节点部署、Platform 接线和人工批准仍由宿主显式执行。

目标是让已有数据、函数、模型服务与算力声明经过明确适配，形成标准 GeoCard、真实执行绑定和有时效的评级证据。SDK 提供参考工具与协议；平台仍负责统一身份、人工审核、预算、主权策略和科学验收。

## 1. 完整路径

```mermaid
flowchart LR
  A[已有文件 / 函数 / HTTP 服务 / CPU 内存] --> B[显式资源清单 Inventory]
  B --> C[FactoryNode: GeoCard + 标准 Schema + 执行适配]
  C --> D[GeoMCP / 官方 MCP 适配器]
  C --> E[NodeAnnouncement: 摘要 + 版本 + 租约]
  E --> F[readiness-v2 自动评级]
  I[独立认证探测器 + 授权样例] --> F
  F --> G[整改问题 / 提案 / 新版 / 复测 / 复核关闭]
  G --> E
  F --> H[独立管理员批准节点及资源]
  H --> J[统一目录: 保留原属节点及工具绑定]
  J --> K[GovernedExecutor: 每步重新准入]
  K --> D
  D --> L[ResultManifest + 版本与输入输出摘要]
```

默认不扫描网络、不启动广播线程、不安装第三方插件、不从配置 import/eval Python。生成项目、启动服务、广播、授权探测、人工审核均为显式动作。无论资源来自官方还是第三方，执行准入使用相同规则。

## 2. 第一批适配范围

| 已有资源 | 自动化能力 | 仍需提供方补充 / 宿主实现 |
|---|---|---|
| GeoJSON FeatureCollection | 受限目录发现、内容读取、SHA256、内容摘要、GeoCard、可调用读取工具 | 来源、许可、发布版本、空间语义与科学有效性；结构检查不证明几何有效 |
| CSV | 列名和行结构检查、内容摘要、table/1 卡、可调用读取工具 | 字段含义、单位、时间、地理关联、许可与版本；CSV 值保留字符串 |
| 已有 Python 函数 | 可信宿主显式注册；支持常用类型注解转 JSON Schema；自动包为 Skill/Model | 复杂类型显式契约；依赖安装、隔离和任务取消由宿主管理 |
| HTTP JSON 算子/模型服务 | 精确地址白名单、POST JSON、输入输出校验、凭据引用、响应字节和超时限制 | 实际服务、权重、推理环境、许可、适用域；当前认证适配为 X-API-Key |
| 本机 CPU / 内存 | 只读采集容量、Compute 卡；未知 GPU 和空闲容量保持未知 | 独立容量核验、GPU 检测、排队、租约分配和任意计算任务执行 |
| STAC / OGC / OpenAPI / MCP 元数据 | 复用已有 registration 导入器，经 resource_from_metadata 转为可审清单 | 默认 catalog；人工确认端点、契约和适配器后才执行；不会把任意 OpenAPI 自动变成 POST 服务 |

当前不自动处理大型栅格分块、任意模型权重、容器作业、任意 shell 命令。纯 Compute 卡和模型介绍卡可以登记评级，但没有执行绑定就不能冒充可运行资源。已有文件默认每个 2 MB，上限可显式配置至 100 MB；大文件应复用 STAC/COG 等独立数据服务适配。

## 3. 从本地数据生成节点

在本 checkout 安装所需依赖：`pip install '.[server]'`；官方 MCP 传输另选 `.[mcp]`。轻量 core 不强制安装地图、栅格或 LLM 框架。

```sh
# resource_root 必须是提供方明确选择的数据目录。输出目录必须尚不存在。
geonode-factory init ./my-data --node-id institution-a --name Institution-A \
  --operator Institution-A --endpoint http://127.0.0.1:9841 \
  --include-local-compute --output ./generated-node

# 编辑生成的 inventory，补来源/许可/发布版本、可见性、发布成熟度等。
# generate 只生成可审文件；inspect 只离线检查，不探测、不执行、不批准。
geonode-factory inspect ./generated-node/inventory.json --output ./first-inspection

# 通过本机私密环境配置 GEONEXUS_NODE_API_KEY 后启动；不将密钥写进清单。
geonode-factory serve ./generated-node/inventory.json --port 9841
# 或以独立进程/端口提供官方 MCP HTTP（不是两个协议自动共用一个端口）：
geonode-factory serve ./generated-node/inventory.json --protocol mcp --port 9842
```

init 默认仅发现 .geojson / .csv，最多 100 项，遍历最多 10,000 个目录项，跳过符号链接。清单读取、资产读取都有字节预算；路径不能逃离所选根目录。不把私有文件路径放入广播 GeoCard，且禁用旧 /artifact 通用文件出口。只要含非公开资源，整个节点描述也要求认证；公开节点的执行仍要求密钥。

缺少许可证、发布版本、来源时会生成缺项报告。内容摘要仅是快照身份，自动生成的 snapshot- 版本不算提供方正式发布。**不会推测许可证、把文件名当真实版本，或因为网页可访问就认定数据真实。** inspect 需要可构建的资源；非法绑定先通过 generate 的缺项报告和整改工具修订。

完整清单结构见 [node-inventory.schema.json](../src/geonexus/data/node-inventory.schema.json)。Python 接入在可信宿主中使用 `callable_resource` 返回的描述和 handler 注册表，再实例化 `FactoryNode`；配置文件仅记录 handler 名，不加载 Python 代码。可执行范例见 [resource_node_demo.py](../examples/resource_node_demo.py)。

## 4. 广播与人工准入

```python
from geonexus.admission import AdmissionService, RatingPolicy
from geonexus.node_factory import FactoryNode

# inventory / handlers 由提供方准备，node_key / registry_key 从宿主凭据服务读取。
factory = FactoryNode(inventory, api_key=node_key, handlers=handlers)
announcement = factory.announcement(ttl_seconds=3600)
receipt = factory.node.announce(registry_url, announcement, api_key=registry_key)

# Platform 参考服务：生产身份映射必须连接既有认证系统。
policy = RatingPolicy(version="readiness-v2", require_execution_verified=True,
                      trusted_issuers={"platform-independent-inspector"})
service = AdmissionService("admission.sqlite3", policy)
```

SDK 自带 SQLite 仅是参考持久化，不替代 Platform 的 PostgreSQL/RuoYi。`Principal` 由已认证宿主生成；不能信任客户端自报的 issuer、reviewer 或 scopes。提交人即使同时有管理员权限，也不能自批或自证。节点审批和各资源审批分别记录；高分不自动批准。

心跳续租时内容和 revision 不变，摘要保持一致；改动任何声明、绑定、版本或资源，必须递增 revision。旧审批不继承到新清单，证据只能用于匹配的资源/清单摘要。已启动 Factory 的本地文件变化会拒绝读取，须重新构建、声明、探测与审核。

适配器配置（包括上游 HTTP 地址和凭据引用）也计入摘要。Python 函数及其可调用闭包的代码对象有独立摘要，运行前检查是否变化；该摘要与解释器/构建环境有关，不是跨环境的源码发布标识，也不证明依赖包、可变状态或远程模型实现未变。相关验证保持 unknown，需要提供方固定依赖/模型版本并由宿主独立重放。

## 5. 评级模型升级

readiness-v1 保留兼容默认；新接入链显式选择 readiness-v2：

| 输出 | 判定 |
|---|---|
| 工程准备度 A/B/C/D 或 not_ready | 沿用五维权重与固定分母；未知证据计零，不因证据少而升分 |
| 声明完整性 | 许可占位词、自动快照版本不算完整；生产档缺许可、提供方、来源或发布版本时阻断审批 |
| 接口契约 | 标准 JSON Schema 输入和输出；逻辑 grid/table 不能直接用作 JSON Schema type |
| 节点可用性 | 需要当前独立健康证据；声明在线或 HTTP 成功不等于可信在线 |
| 可编排资源比例 | 排除纯目录和契约阻断资源；严格模式只计当前独立执行验证通过的资源 |
| Data 完整度 | table/1 按列/访问/快照/契约评价，不虚构 CRS；访问验证不等于全域覆盖或精度验证 |
| Compute 容量档 | CPU/内存声明、独立验证、实时空闲分别表示；无 GPU 不直接扣信任分 |
| 科学正确性 / 可复现性 / 来源 / 许可 / 发布核验 | 各自独立状态和证据，不由通用执行探测自动判 pass |

`NodeVerifier.run(node_id, samples_by_resource, authorized=True)` 对指定样例运行健康与契约/执行检查，限制探测次数；只接受配置中的独立可信探测器。未提供样例的资源保留未测，失败和过期证据阻断，不会静默消失为通过。示例成功只证明这次样例可运行，不能证明所有输入、科学适用性或结果质量。

HTTP 算子探测会实际调用服务，可能产生费用，因此不能在目录发现时自动执行。宿主必须控制预算、目标网络边界和调用授权。探测记录只留样例/输出摘要及引用，不存原始敏感输入或凭据。

## 6. 整改闭环

统一 `node-assessment/1.0` 文档串联治理与离线工具，包含准确声明、绑定、资源摘要、分项评级、证据状态和来源快照摘要。新后台只需读取新增 GET /api/v1/nodes/{id}/assessment-document；旧 assessment 返回格式保留。

1. `RepairJournal.refresh` 对当前声明诊断，形成稳定问题 ID 和审计事件。
2. 旧版 `draft_binding` 可依据调用方提供的样例形成候选契约；样例来源仍是未核验，不能生成许可证或科学证据。
3. 发布者可 `RepairJournal.propose` 提交与原快照、原绑定、对应问题一致的提案。此动作只保存候选，不修改、部署或批准节点。
4. 提供方审阅并显式部署新声明；版本变更使旧授权失效。
5. 独立探测器对新版重测；审核人 `close` 必须看到问题已消失且对应验收证据当前有效。删除/重命名资源不能充当修复证据。
6. 声明变更或关闭依据过期，`refresh` 将原问题标为 needs_retest；这些检查由宿主定时任务或显式操作触发，不是后台常驻线程。

通用工具支持许可、契约、数据访问、模型执行、算力和科学/复现证据等问题；特定领域、部署或身份问题需要宿主验收适配器，不能凭一段“已修复”备注关单。旧 v1.1.2 离线诊断/草拟接口保留。

节点健康缺失/失败、独立容量检查失败及租约过期同样生成节点层整改项；节点关单绑定当前清单和相应独立证据，健康证据过期后重新待测。补写一个“在线”字段不能关闭问题。

## 7. 真实编排与验收

`GovernedExecutor` 使用显式有序 DAG，步骤引用 node_id、resource_id、manifest_digest，参数可通过 `$step` 和 path 引用前序结果。每步重新读取声明、审批、证据、版本与依赖，向真实节点派发 geo.execute，并检查输出契约和宿主结果验收回调。

宿主 `context_provider` 必须逐资源提供经认证的访问、当次授权、预算、主权和任务契约决定；依赖也单独检查。SDK 不接受用户请求体中的五个 true 作为授权。`client_factory` 按准确属主解析凭据；无匿名回退或替代工具。节点收到期望摘要不匹配时拒绝调用。

结果生成现有标准 ResultManifest，保留每步 request_id、节点与资源版本、输入输出摘要；可用 artifact_sink 连接现有资产库。synthetic 必须显式声明，科学验证默认 unknown。Factory 自身不开放未经审阅的 pushdown/federation 请求参数；跨节点路径经宿主 executor 明确组织。

这里的预算包括调用次数、派发截止时间、节点并发、文件/响应字节及 HTTP 超时。完整财务配额、硬取消、可信代码沙箱、持久任务队列、分布式原子撤销、服务端细粒度租户授权仍由宿主实现。节点 API key 是本适配器的可信调用边界；公开生产部署需要 TLS、凭据轮换及现有身份网关。

## 8. 可复现 Demo

```sh
python examples/resource_node_demo.py --output /tmp/resource-node-live-demo
```

Demo 在自动分配的回环端口启动两个 GeoNode 和一个 HTTP 模型服务，完成：合成 CSV → 既有 Python 筛选函数 → 跨节点 HTTP 汇总模型 → ResultManifest。结果为 350，仅验证工程链路，**不是实际洪灾人口评估，也不把汇总方法声称为训练模型**。

同时验证缺许可证不能批准、独立探测、修复后证据关单、官方 MCP HTTP 初始化/工具发现及调用、撤销阻断；运行结束关闭自身服务，不修改既有 Platform、第三方节点或用户账号。凭据仅驻留内存；输出目录不要复用，因为拒绝覆盖已有结果。

后续接入 Platform 时应按“Java 身份映射 → PostgreSQL 治理与整改事件 → 单一目录 → GeoHarness 共用准入 → 真实领域样例与科学验收”逐层实施。本次 SDK 开发不会自动部署这些平台改动。
