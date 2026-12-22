# CEDAR 1.0.2 开发预览

本机 MCP 功能已开发完成，待个人授权和真实会话验收，尚未正式发布。当前稳定版为 [1.0.1](releases/1.0.1.md)。

本次拆分工作流任务和执行记录，加入本机 MCP 执行诊断、Web 授权、PKCE 兑换与刷新令牌轮换。本机 MCP 已接入内置令牌，支持授权管理、撤销和逐请求复核。新增远程 MCP 配置离线检查，远程启动仍禁用。只支持[用户本地 Agent 直连](apps/mcp/local-agent.md)，提供六个可配置的只读工具，不提供项目级 Agent。

从 1.0.1 升级开发环境时，先同步依赖，在隔离数据库验证 `d102_workflow_tasks` 和 `d103_oauth` 两项迁移。授权页面依赖 Web 构建产物。共享环境变更前需维护者评审。

已统一应用内认证与业务查询的数据库配置。Python、API、CLI、MCP 握手、Web 和锁文件版本均为 1.0.2。

本地隔离 PostgreSQL 全量测试 200 项通过，Alembic 无模型差异，Web 类型检查和构建通过。本机开发库已完成 `c3e4a8d9f201 → d103_oauth` 升级核对，并通过本地 MCP SDK Host 跑通 OAuth 授权、令牌轮换、`inspect_attempt` 调用与撤销验证。

[数据库隔离与版本核对](releases/1.0.2.md#数据库隔离与版本核对) · [完整预览说明](releases/1.0.2.md) · [版本索引](releases/README.md) · [验收清单](harness/plan/release_1.0.2/checklist.md)
