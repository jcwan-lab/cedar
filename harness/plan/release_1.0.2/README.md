# CEDAR v1.0.2 · 本机 MCP 交付记录

v1.0.2 是 CEDAR 本阶段的收官版本。项目进入维护阶段，按需修复缺陷与安全问题。用户可通过自己的本地 Agent 直连 CEDAR，只读查询已有数据。模型和会话由用户的客户端管理。

- [发布说明](../../../releases/1.0.2.md)列出版本变化、升级步骤和验证结果。
- [本机接入指南](../../../apps/mcp/local-agent.md)说明如何启动服务、完成授权和验证工具。
- [工具清单与 API 映射](tools.md)区分已交付的六个工具和设计时考察过的接口。
- [调用与验收用例](implementation.md)、[联调记录](remote-mcp.md)和[验收清单](checklist.md)供维护时复查。

## 用户要解决什么问题？

### 1. 评估失败了，应该先查什么？

用户问「这轮为什么没出分？能只跑失败的三条吗？」外部 Agent 需要明确工作区、评估和目标执行。

假设 Argo 已成功，但产物校验发现三条样本缺少预测。本地 Agent 应指出缺失的样本键、告警出处和检查步骤。它可以建议检查 Runner 的输出清单，不能据此断言模型服务超时。若用户正在查看旧记录，答案须注明是哪一次执行。

评估是类型为 `evaluation` 的 WorkflowTask，旧接口称它为 Run。每次实际执行叫作 WorkflowAttempt。当前 CEDAR 支持在原 Run 下创建一次**全量** Attempt，沿用冻结输入并保留历史结果。本地 Agent 要说明这个成本差异，用户只要求补跑三条时不能擅自改成全量重跑。

### 2. 哪一版数据参与了评估，指标变化可信吗？

用户选两次评估，问「WER 降了，能说明新模型更好吗？」本地 Agent 先查两次最新执行是否成功、测试集与评估方案是否可比。对照两边的清单、Runner、输入和指标定义，有差异就列出具体差异以及对结论的限制。

可比时，由程序按指标方向计算增减，只返回指标差异，不定位退步样本。用户可从证据链接查看冻结版本和对应的验收修订。缺少数据集权限时仅显示可见的评估信息。即使指标改善，也不能凭差值推断因果。

## 工作流数据模型

[WorkflowTask、WorkflowAttempt 和评估扩展](../../architecture/runner.md)已实现。本机开发库与测试库已完成同步，见[同步记录](../../architecture/runner.md#已有环境同步记录)；其他共享与远程环境仍待同步。API 与 MCP 继续使用原评估 ID。通用任务执行引擎不在本次改动范围。

## 进度与交接

以下记录保留各阶段当时的状态。最终范围以 v1.0.2 发布说明为准。

| 日期 | 状态 | 证据与下一步 |
| --- | --- | --- |
| 2026-12-17 | 计划已起草，M0–M4 待开发 | 已核对 1.0.1 的重跑、权限和对比语义。下一步建立 M0 合成夹具和基线。 |
| 2026-12-18 | 本地 stdio 与首个只读工具已实现，未提交 | 服务端迁至 `apps/mcp`，SDK 客户端仅用于测试。[协议测试](../../../tests/test_mcp.py)验证发现和非法输入，[评估测试](../../../tests/test_evaluations.py)验证独立进程查询、执行归属与撤权。专用测试库运行 `.venv/bin/pytest -q`，78 通过、0 失败。下一步用 Inspector 复核，再接入远程授权。 |
| 2026-12-18 | 调整交付顺序 | 先验收 ChatGPT 单工具会话，再扩展工具。远程传输、授权及真实会话待验证。 |
| 2026-12-18 | [MCP 结构拆分](../../architecture/mcp.md)完成，未提交 | 隔离测试库全量测试 79 项通过。仍只注册执行诊断，下一步接入 Streamable HTTP。 |
| 2026-12-18 | [工作流任务类型](../../architecture/runner.md)已加入响应契约 | 评估任务和 MCP 诊断返回 `evaluation`，`general` 预留。专用库全量测试 80 通过，Web 构建及 OpenAPI、MCP 契约检查通过。 |
| 本地验证 | 任务表拆分，待维护者评审 | PostgreSQL 旧库升级、回退、再升级各比对 3 项任务、4 次执行、4 条指标、8 条预测、4 项后台作业及 4 条 Outbox 事件，逐字段一致。全量 81 项通过，Web 构建和 Alembic 检查通过。 |
| 本地验证 | 工作流任务查询已实现，待注册 | 隔离 PostgreSQL 上运行 `.venv/bin/pytest -q`，93 项通过、0 失败。已验证分页、权限与任务到执行的 ID 映射。首次 ChatGPT 会话尚未验收。 |
| 本地验证 | 首批六项只读工具已实现 | 在隔离 PostgreSQL 上运行 `.venv/bin/pytest -q`，95 项通过、0 失败。SDK 内存会话覆盖六项工具，1,000 条预测中 998 条为空，返回 10 个异常键。默认 stdio 仍只开放诊断，远程验收待完成。 |
| 本地验证 | FastAPI 已挂载可选的本机 Streamable HTTP | 隔离 PostgreSQL 上 `.venv/bin/pytest -q` 共 99 项通过，0 失败。Uvicorn 与 Inspector CLI 2.13.0 完成工具发现和诊断，返回 `utt-002`。另验证非法 Origin、断线后重新请求、开关两种状态下 CLI 健康检查成功。远程 OAuth 和 ChatGPT 未验证。 |
| 本地验证 | OAuth 资源服务器和用户映射 | 隔离 PostgreSQL 上 `.venv/bin/pytest -q` 全量 104 项通过。另用临时 HTTPS 公钥服务和 Uvicorn 验证资源发现及两次工具列表请求，公钥下载一次。未连接真实身份提供方或 ChatGPT。 |
| 本地验证 | 内置 OAuth 第 01 阶段，待维护者评审 | 专用 PostgreSQL 完成 `d102_workflow_tasks → d103_oauth → d102_workflow_tasks → d103_oauth`。Alembic 检查一致，五项约束测试通过，全量 109 项通过。已有环境未同步。 |
| 本地验证 | 内置 OAuth 第 02 阶段，待维护者评审 | 隔离 PostgreSQL 上 `.venv/bin/pytest -q` 全量 122 项通过、0 失败，Alembic 无差异。本机 Uvicorn 实测 401、发现、302、pending 与无效授权码拒绝。未接入真实客户端。下一步完成登录与确认页。 |
| 本地验证 | 内置 OAuth 第 03 阶段，待维护者评审 | 隔离 PostgreSQL 全量 129 项通过，Alembic 无差异，Web 构建通过。本机 Chrome 桌面登录允许、移动视口复用会话拒绝均通过，回调由测试拦截。下一步验证 PKCE 与令牌兑换。 |
| 本地验证 | 内置 OAuth 第 04 阶段，待维护者评审 | 隔离 PostgreSQL 全量 144 项通过，Alembic 无差异。Chrome、Uvicorn 与临时客户端走通登录、S256 兑换、轮换及重放撤销。已验签并验证并发与回滚。尚未接入真实 ChatGPT，下一步接通内置令牌与 MCP。 |
| 本地验证 | 内置 OAuth 第 05 阶段，待维护者评审 | 隔离 PostgreSQL 全量 154 项通过，Web 构建和 Alembic 检查通过。Chrome、Uvicorn 与本机临时客户端完成授权、轮换、工具发现、取消和确认撤销。验证旧令牌失效、跨用户隔离及诊断目录撤权。真实 ChatGPT 和远程 HTTPS 待验收。 |
| 2026-12-22 | 本机开发库迁移与本地 MCP Host 联调通过 | 本机开发库 `cedar` 与测试库 `cedar_test` 从 `c3e4a8d9f201` 升级至 `d103_oauth`（含 `d101`、`d102_workflow_tasks`、`d103_oauth`），`alembic check` 均无差异；`cedar` 迁移前已全量备份，4 项任务、5 次执行、5 条指标、9 条预测、7 条后台作业与 7 条 Outbox 事件逐字段一致，多执行历史报告及 `inspect_attempt` 均正常。本机预注册 `local-host` 并启用 `CEDAR_MCP_HTTP_ENABLED=true`、`CEDAR_OAUTH_ISSUER=http://127.0.0.1:8000`，使用 MCP Python SDK `streamable_http_client` 走通未认证 401、OAuth 发现与 JWKS、Web 授权确认、S256 PKCE 兑换与 RS256 验签、`tools/list`（仅 `inspect_attempt`）、指定历史第 1 次与最新第 2 次执行（含 `run_id` 兼容）调用、刷新令牌轮换及 Web 撤销后 `/mcp` 返回 401、`/token` 返回 `invalid_grant`。离线测试 35 通过、`cedar_test` 集成测试 59 通过、Web 构建通过。下一步推进第 06 阶段（远程 HTTPS 边界与外部 Agent 真实对话验收）。 |
| 本地验证 | 06A-01 双模式配置完成，待维护者评审 | 临时 PostgreSQL 上 `.venv/bin/pytest -q` 全量 188 通过、0 失败，Alembic 无差异。按[离线检查说明](../../../apps/mcp/README.md#远程配置离线检查)使用临时 RSA 密钥通过，独立进程验证同一配置无法启动 FastAPI。未开放公网。后续按[本机联调计划](remote-mcp.md)验收，取消公网与局域网接入。 |
| 2026-12-22 | 本机回环与 SDK 通过，真实 Agent 对话待验收 | [回环实测记录](remote-mcp.md)覆盖两次执行、双账号隔离、刷新与撤销。新增历史执行回归后，隔离库 `.venv/bin/pytest -q` 188 通过、0 失败。 |
| 本地复核 | 1.0.2 开发完成，待 06B、06C | 隔离库全量 195 项通过，含回调变更后同意及拒绝的回归用例。Web 类型检查和构建通过。已核对本机 401 发现响应和 Codex 生成的回调地址。 |
| 发布前复核 | 已修复自定义数据库配置并统一版本 | `./dev/test.sh` 全量 200 通过，含 4 项双库隔离和 1 项版本一致性测试。Alembic 检查、Web 类型检查与构建通过。待 06B、06C 和维护者评审。 |
| 2026-12-22 | 发布 `v1.0.2` | 维护者确认已在独立会话完成个人验收。代码与合并提交 `7f0ec64` 一致。 |
