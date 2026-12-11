# GeoNexus Contracts — GeoMCP 协议契约

> **拥有者：Java 团队（mgbackend 仓库）**
> 本目录是 Java mgbackend（RuoYi）项目的一部分，由 Java 团队拥有并维护。
> Python 团队通过 SDK 的 `tests/conformance/` 保证 GeoMCP 实现正确性。

## 定位

契约文件定义 Java 和 Python 之间的接口约定，包含三层：

| 层 | 内容 | 文件 |
|----|------|------|
| 接口形状 | 请求/响应的 JSON 结构 | `geomcp-openapi.yaml` |
| 行为语义 | 正常/异常路径的完整响应 | `mocks/*.json` |
| 版本承诺 | 契约版本号代表的功能集合 | `VERSION` |

## 文件结构

```
geonexus-contracts/          ← 此目录将移入 mgbackend 仓库
├── VERSION                  ← 契约版本号（只在变更时 +1）
├── geomcp-openapi.yaml      ← OpenAPI 3.0 规范
├── mocks/                   ← 标准 Mock 响应（Java 侧独立开发用）
│   ├── capabilities.json    ← geo.capabilities 响应
│   ├── describe.json        ← geo.describe 响应
│   ├── execute-ndvi.json    ← geo.execute(ndvi) 成功响应
│   ├── execute-change.json  ← geo.execute(change) 成功响应
│   ├── health.json          ← GET /health 响应
│   └── errors/              ← 5 种错误场景
│       ├── contract-not-satisfied.json
│       ├── skill-not-found.json
│       ├── geocard-not-found.json
│       ├── execution-failed.json
│       └── invalid-argument.json
└── conformance/
    ├── index.json            ← 一致性类索引：每个类的版本、层级、向量文件与 fixture 描述
    ├── vectors.json          ← core/1.0 向量（19 个；V014–V019 为 1.1.0 新增）
    └── classes/              ← 各一致性类的向量（1.1.0 起）
        ├── recipe.json             geo.plan（2005/2006）
        ├── model.json              geo.invoke
        ├── pushdown.json           pushdown_spec（2008）
        ├── federation.json         federated_sources（2009）
        ├── operations.json         身份/配额/幂等（2010–2013）
        └── contract-binding.json   GAAG 合约门控（2007，实验性）
```

## 一致性类与向量（1.1.0）

节点**必须**通过 `core` 的全部向量；其余类只有在节点于 `geo.capabilities.conformance`
里声明了它时才必须通过（声明即承诺）。`index.json` 描述每个类用到的 fixture
（参考节点、仅 core、带写鉴权、带配方目录……），描述是语言无关的，
两方各自按描述搭建等价节点。

向量格式在 1.0.0 基础上**只加不改**：

| 字段 | 含义 |
|------|------|
| `fixture` | 向量所需的节点形态（缺省为该类的 `default_fixture`） |
| `client` | `local`（本机，缺省）或 `remote`（非本机地址）——用于 C7 |
| `headers` | 额外 HTTP 头（如 `X-API-Key`） |
| `setup` | 先按序发送的请求（同 client/headers，不校验响应），用于幂等类向量 |
| `expect.errorReason` | `error.data.reason` 必须相等 |
| `expect.httpStatus` | HTTP 状态码必须相等 |
| `expect.resultIncludes` | `{键: [元素]}`——结果中该列表必须包含这些元素 |
| `expect.resultEquals` | `{点号路径: 值}`——如 `pushdown.decision: local` |

Python 侧由 `tests/conformance/test_contract_vectors.py` 逐条执行本目录的向量
（经真实 HTTP 传输），并校验：索引覆盖全部一致性类、每个类拥有的错误码都有向量、
mocks 与 SDK 的能力清单一致。契约与实现漂移会直接让 CI 变红。

## 谁负责什么

| 团队 | 负责 | 不负责 |
|------|------|--------|
| **Java 团队** | 维护 `geonexus-contracts/` 目录下的所有文件 | 不需要关心 Python 端如何实现 GeoMCP |
| **Python 团队** | 通过 SDK 的 `tests/conformance/` 保证 GeoMCP Server 实现正确 | 不需要关心 Java 端如何使用 Mock |

## 版本管理

```
VERSION 文件内容：1.2.0
```

- 契约文件变更时（新增方法、修改响应结构、增加 mock），VERSION +1
- SDK 版本号与契约版本号解耦——SDK v1.1.0 可能契约仍是 v1.0.0
- Java 的 `pom.xml` 中显式声明契约版本号

```xml
<!-- mgbackend/pom.xml -->
<properties>
    <geonexus-contracts.version>1.2.0</geonexus-contracts.version>
</properties>
```

## 变更流程

```mermaid
sequenceDiagram
    participant Java as ☕ Java 团队
    participant Python as 🐍 Python 团队

    Note over Java,Python: 场景：Java 需要新增一个 mock 响应

    Java->>Java: 修改 geonexus-contracts/mocks/ 文件
    Java->>Python: 提 PR 到 SDK 仓库告知变更
    Python->>Python: 确认 SDK 的 GeoMCP 实现是否兼容
    Python-->>Java: 兼容？CR+1 / 不兼容？要求修改
    Java->>Java: 合并到 mgbackend 仓库
    Python->>Python: 更新 SDK tests/conformance/ 对齐

    Note over Java,Python: 场景：Python 需要新增一个 GeoMCP 方法

    Python->>Python: 修改 SDK tests/conformance/ 向量
    Python->>Java: 提 PR 到 mgbackend 仓库告知变更
    Java->>Java: 更新 geonexus-contracts/ 对齐
    Java->>Java: 更新 java-client 实现
    Python-->>Java: 确认 Java 侧兼容
    Java->>Java: 合并到 mgbackend 仓库
```

## 版本历史

| 契约版本 | 日期 | 变更 |
|----------|------|------|
| 1.0.0 | 2026-09 | 初始版本：4 方法 + 5 错误码 + 7 技能 |
| 1.1.0 | 2026-11 | 加法式：一致性类与能力清单（`conformance` / `conformance_classes` / `security`）；各类向量（core 19 个 + `classes/*.json` 29 个）；错误码 2005–2013 登记归属与分配规则；安全底线 C7（无写鉴权节点拒绝远端写，HTTP 401 / 2011）；2010/2011 的 HTTP 状态在所有层一致（429 / 401 / 403）；`mocks/errors/authorization-required.json` |
| 1.2.0 | 2026-11 | 加法式：`geo.describe` 的 `disclosure`（L1/L2/L3）参数，SYS 字段永不返回；GeoCard 1.1 的 ISO 19115 对齐模块（见 SDK `docs/GEOCARD_ISO19115.md`） |
