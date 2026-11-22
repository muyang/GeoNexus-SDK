# GeoNexus-SDK v1.1.4

发布日期：2026-11-22。本次发布整合资源转节点、可执行评级与整改闭环，以及可选联邦运营组件。

## 主要变化

- **资源转标准节点**：GeoJSON/CSV、显式 Python 函数、白名单 HTTP 数据/算子/模型及真实声明的算力，生成 GeoCard、节点清单和可调用绑定。文件或契约变更使旧快照失效。
- **评级与整改**：readiness-v2、统一 assessment 文档、独立观测、RepairJournal、复测及逐步治理执行；缺许可/来源/发布证据不能由占位内容补齐。
- **身份与隔离**：HTTP 和官方 MCP 按每次请求识别身份；同步/异步共用受信调用上下文、租户工作区、凭据解析及结果 ACL。治理节点拒绝使用全局 OGE/转发凭据。
- **节点配额**：SQLite 原子预留、并发/速率/日次数/月 CPU、持久用量、幂等结算；计量失败保留待对账，属主可凭证据执行本机对账。
- **证据运营**：自报租约和持久序列、后台分层探测、预算与退避、新鲜度、撤销墓碑、限定机构签名互审、冲突处理、申诉恢复及跨注册中心撤销/恢复订阅。
- **共享契约**：提供 Platform/GeoHarness 已消费的 planning 与 agent_contracts。

## 安装与使用

```sh
pip install 'git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
pip install 'geonexus-sdk[mcp,server] @ git+https://github.com/muyang/GeoNexus-SDK.git@v1.1.4'
```

入口：`georegister`、`geonode-admission`、`geonode-repair`、`geonode-factory`、`geonode-ops`、`geonode-quota`。旧入口与默认无治理部署保持兼容。GeoCard 和 GeoMCP 协议版本独立于 SDK 包版本，不随 v1.1.4 改号。

详见[资源转节点](resource-node-factory.md)、[联邦运营与部署](federated-operations.md)、[准入评级](node-admission-rating.md)和[辅助整改](node-remediation-toolkit.md)。

## 验证与边界

发布验收（Python 3.12）：完整功能回归 **1,014 项通过**；语句覆盖率 **81%**；Ruff lint 与格式检查通过；mypy 检查 143 个源文件通过；文档一致性检查通过；wheel 与 sdist 构建、wheel 安装及版本/入口导入验证通过。

发布整理同时补齐类型声明与空值边界，按既有 Ruff 配置统一格式；修正 OGE 缺少 processId 时的 HTTP 状态归属，以及轮询失败时读取不存在异常属性的问题，并增加两项回归。
本地治理 Demo 使用合成点与真实 HTTP；它验证隔离、配额、签名、恢复及撤销同步，不代表真实数据的科学结论。

默认计量仅为 Python thread CPU；GPU/子进程计量及 OS 沙箱由节点属主提供。SQLite 为单节点参考存储，未宣称多主或大规模压力验收。审查机构/密钥由宿主核验，签名证明归属，不替代科学验证。注册中心不分配远端预算，人工审核和主权策略保持独立。

本次只向指定 GitHub 仓库提交源码和 v1.1.4 标签；不上传 PyPI，也不切换现有平台、客户端或数据库。
