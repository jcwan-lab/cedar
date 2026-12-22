# CEDAR v1.0.2 · 本机 MCP 调用与验收用例

[返回版本记录](README.md) · [服务端架构](../../architecture/mcp.md) · [工具输入与输出](tools.md#工具输入与输出)

## 外部 Agent 如何连接？

用户自己的本地 Agent 是 MCP Host。它管理会话和 MCP 客户端，负责选择工具并解释结果。CEDAR 校验身份与权限，返回结构化数据。

- **stdio** 由 Host 启动本机 Python 子进程。服务端从进程环境读取 CLI 会话，每次调用复核身份。标准输出只传输协议消息。
- **Streamable HTTP** 由 [FastAPI](../../../apps/api/main.py) 按需挂载 [`/mcp`](../../../apps/mcp/transports/http.py)，默认关闭。仅允许本机回环直连。启动时选择 CLI 会话、外部 OAuth 或[内置 OAuth](../../architecture/oauth.md)。
- **授权管理** 使用内置 OAuth 时，用户在 CEDAR 完成登录、允许或拒绝授权，随后可在「已授权应用」撤销。客户端负责令牌兑换和刷新，令牌不交给模型。

## 维护时怎样验证？

| 场景 | 预期结果 |
| --- | --- |
| 查询重跑前的失败记录 | 指定历史 `attempt_id` 时返回该次执行，省略时返回最新执行 |
| 执行失败但缺少样本证据 | `inspect_attempt` 标明证据不足，不推断具体缺失样本 |
| 两次评估使用不同的冻结输入 | `compare_runs` 先检查可比性，不能比较时列出原因 |
| 同一用户 ID 在两个数据库中有不同工作区 | OAuth 和工具查询都使用当前应用配置的数据库 |
| 用户撤销授权 | 旧访问令牌无法继续调用工具，刷新请求失败 |
| 用户要求重跑 | MCP 没有写入工具，执行记录和排队任务数量不变 |

运行 `./dev/test.sh` 可在临时 PostgreSQL 中回归验证。真实客户端的核对步骤见[本机联调记录](remote-mcp.md)。
