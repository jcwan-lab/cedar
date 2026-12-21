# MCP 服务端架构

CEDAR 通过 stdio 或本机 Streamable HTTP 提供 `inspect_attempt`。两种传输共享工具注册和业务查询。HTTP 默认关闭，仅开放本机回环地址。启动时选择 CLI 会话、外部 OAuth 或[内置 OAuth](oauth.md)。三种模式互斥。启动命令见[运行说明](../../apps/mcp/README.md)。

## 跟一次 HTTP 诊断读代码

假设一次任务重跑成功，用户要查第一次缺少了哪些预测。客户端需要传第一次的 `attempt_id`。省略它会查询最新执行。

1. [配置](../../apps/api/core/settings.py)读取 `CEDAR_MCP_HTTP_ENABLED`。[FastAPI 入口](../../apps/api/main.py)在 `create_app` 中按开关注册精确路径 `/mcp`。这条 ASGI 路由直接交给 SDK 发送响应，无需跳转到带尾斜杠的路径。
2. [传输层](../../apps/mcp/transports/http.py)的 `run` 在每次 FastAPI 启动时新建一个 `StreamableHTTPSessionManager`。退出时先停止 SDK 任务组，再释放数据库连接池。
3. 每次 POST 都进入 `MCPHttpEndpoint.__call__`。先校验来源地址、转发头、Host 和可选的 Origin，再在线程池中执行 [CLI 会话认证](../../apps/mcp/auth/http.py)或 [OAuth 访问令牌认证](../../apps/mcp/auth/oauth.py)。此时会关闭认证用的数据库会话。只将用户 UUID 放进请求级 `ContextVar`，请求结束或取消时复位。
4. SDK 的 `handle_request` 处理 JSON-RPC、协议版本和 SSE 响应。客户端依次发送 `initialize`、`notifications/initialized`、`tools/list`、`tools/call`。无状态模式每个请求单独创建传输，不签发 MCP 会话 ID。断线后可重新请求，不提供事件重放。
5. [服务端](../../apps/mcp/server.py)将发现和调用交给同一个[注册表](../../apps/mcp/registry.py)。`tools/list` 只列出已启用定义。`tools/call` 校验工具名和参数，工作线程通过 [tool_context](../../apps/mcp/dependencies.py)创建业务数据库会话并读取请求身份。
6. [诊断服务](../../apps/api/services/agent_tools/inspect_attempt.py)检查评估模块权限，[报告查询](../../apps/api/services/evaluation/reports.py)检查工作区、目录和执行归属。工具返回结构化证据，SDK 在该 POST 的 SSE 响应中返回结果。身份无效在 HTTP 层返回 401，已认证但无权读取的数据由工具返回脱敏错误。

HTTP 入口只允许本机直连。不要通过反向代理转发。下一阶段需要验证真实授权服务器、客户端授权流程和远程来源策略。

## OAuth 如何确定用户

### 内置签发方

[Bootstrap](../../apps/api/main.py)把本机公钥验证器传给 [BuiltinResource](../../apps/mcp/auth/oauth.py)。每次 POST 验证访问令牌，再通过[授权查询](../../apps/api/services/oauth/grants.py)核对 Grant、应用和用户。仅把通过检查的用户 UUID 传给工具，工具无法读取原始令牌。

撤销后，新请求在 MCP 入口收到 401。若只收回目录权限，身份仍可验证，调用诊断工具会返回脱敏错误。详情见[授权管理与撤销](oauth.md)和[业务权限回归](../../tests/test_evaluations.py)。

### 外部签发方

例如 Alice 把 CEDAR 添加到支持 OAuth 的 Host。以下前三步中的登录与签发由外部服务负责。

1. Client 未携带凭据请求 `/mcp`，从 401 响应头的 `resource_metadata` 找到受保护资源元数据。GET 元数据时无需凭据。地址由固定配置生成，不信任请求中的转发头。
2. Client 根据 `authorization_servers` 发现授权服务器，在那里完成授权码与 PKCE 流程。访问令牌由 Client 保存，不交给模型。
3. Client 在每个请求上发送 Bearer 头。[OAuthResource](../../apps/mcp/auth/oauth.py)从配置的 HTTPS JWKS 地址读取签名公钥，使用 PyJWT 校验签名、令牌类型、签发方、受众和时间。公钥集缓存 300 秒，未识别的密钥按库策略刷新。
4. 检查 `cedar.read`，用已验证签发方下的 `sub` 找到绑定的 CEDAR UUID。即使令牌里还有 `user_id` 也不使用。每次请求通过[访问服务](../../apps/api/services/access.py)检查账号是否启用。
5. 已认证的 UUID 进入请求上下文。OAuth 仅开放 `ENABLED_TOOLS` 和 `READ_ONLY_TOOLS` 的交集。Alice 被撤销目录权限后，原令牌仍可能有效，工具会拒绝返回该目录的证据。

[授权测试](../../tests/test_mcp_oauth.py)使用临时签名密钥，模拟公钥下载。[业务集成测试](../../tests/test_evaluations.py)让已撤权用户与管理员并发访问同一个执行，检验数据隔离。

## 跟一次 stdio 请求读代码

用户想知道「第一次为什么没出分」。Host 已取得工作区、评估任务（Run）和指定执行（Attempt）的 ID。即使后来重跑成功，诊断也只读取指定执行的证据。

```text
外部 Host 的 MCP Client
    │ stdio
    ▼
apps/mcp/transports/stdio.py
    └─ server.py
       ├─ tools/list → registry.definitions()
       └─ tools/call → registry.lookup(name)
                       └─ tools/evaluations.py
                          ├─ 校验输入
                          ├─ dependencies.py → auth/identity.py
                          └─ apps/api/services/agent_tools/inspect_attempt.py
                             └─ evaluation/reports.py → PostgreSQL
```

1. [进程入口](../../apps/mcp/__main__.py) 调用 [run_stdio](../../apps/mcp/transports/stdio.py)。标准输出只用于协议消息。传输层选择身份解析函数，交给 [create_server](../../apps/mcp/server.py)。
2. [注册表](../../apps/mcp/registry.py) 同时服务于工具发现和调用。重复名称在组装时失败，未知工具在访问数据库前被拒绝。发现工具只返回定义，不代表用户已获数据访问权。
3. [评估工具适配器](../../apps/mcp/tools/evaluations.py) 使用同一份 [Pydantic 契约](../../apps/api/schemas/agent_tools.py) 生成 Schema 和校验参数。诊断接收 `workspace_id`、`task_id` 和可选的 `attempt_id`。省略执行 ID 时读取最新执行。
4. [调用上下文](../../apps/mcp/dependencies.py) 为每次调用建立独立数据库会话。[身份解析](../../apps/mcp/auth/identity.py) 每次重新校验进程提供的 CLI 会话令牌。数据库操作与会话关闭在同一工作线程完成。
5. [业务工具](../../apps/api/services/agent_tools/inspect_attempt.py) 校验模块权限，[评估查询](../../apps/api/services/evaluation/reports.py) 检查工作区、目录可见性和执行归属。返回最多 10 个去重的缺预测样本键。错误响应不回显原始输入、SQL 或连接信息。

任务查询从 [WorkflowTask](runner.md) 读取公共字段，关联 EvaluationTask 校验评估数据集权限。诊断兼容旧参数 `run_id`，与 `task_id` 指向同一行。通用任务不会进入评估诊断。

## 工具如何注册

[统一清单](../../apps/mcp/tools/__init__.py)按用途汇总各业务模块。六个查询工具属于 `READ_ONLY_TOOLS`，写入工具 `WRITE_TOOLS` 和管理工具 `ADMIN_TOOLS` 暂为空。

`ENABLED_TOOLS` 单独决定默认服务可发现和调用的工具，目前仅含 `inspect_attempt`。加入分类不会自动开放工具。集成测试向 `create_server` 注入 `READ_ONLY_TOOLS` 来验证全部六项。客户端不能通过工具参数选择清单。每次调用仍须校验身份和业务权限。

[只读适配器](../../apps/mcp/registry.py)用 `read_tool` 将输入模型、输出模型和业务函数绑定。每次调用先校验参数，再解析身份。工作区和版本使用[资源查询](../../apps/api/services/agent_tools/discovery.py)，报告和对比使用[指标查询](../../apps/api/services/agent_tools/reports.py)。后者与 REST 共用可比性判断，避免生成下载链接或加载预测正文。

[工作流模块](../../apps/mcp/tools/workflows.py)已定义 `WORKFLOW_TOOLS`，首次外部 Agent 远程诊断验收通过后再加入 `ENABLED_TOOLS`。[任务查询](../../apps/api/services/agent_tools/list_workflow_tasks.py)按任务类型限定读取范围。当前只允许评估任务，每个任务返回最新执行 ID。通用任务尚无读取权限规则，输入层拒绝 `general`。

- 在已有模块增加工具时，将定义和调用函数封装成 `RegisteredTool`，加入该模块的工具元组。
- 新增业务模块时，在 `tools/__init__.py` 显式导入并展开该模块的元组。两种情况都无需修改 `server.py`。
- 注册前检查输入输出契约、身份与资源权限。同步更新[协议测试](../../tests/test_mcp.py)中的预期开放名单，避免意外暴露工具。

## 扩展时改哪里

| 变更 | 修改位置 | 验证重点 |
| --- | --- | --- |
| 新增只读工具 | 在 API 层定义契约与业务服务，在 MCP 的 `tools/` 增加适配器，加入对应模块的工具元组 | 列表与调用一致，非法参数和越权请求被拒绝 |
| 本机 Streamable HTTP | FastAPI 生命周期、`transports/http.py` 和 `auth/http.py` | 生命周期、Origin、断线、关闭入口后原有服务可用 |
| OAuth 资源服务器 | `auth/oauth.py` 校验访问令牌与用户绑定 | 验证令牌受众、过期和撤权，禁止复用 stdio 的进程身份 |
| 新增内置助手（待评估） | 直接复用 API 业务工具 | 沿用权限和输出限制，避免重复实现诊断 |

FastAPI 仅在应用组装时按需加载 MCP 传输，业务依赖方向为 `apps/mcp → apps/api/services`。API 业务层不导入 MCP SDK。客户端与合成数据留在测试中。当前只读工具不会触发重跑。

[运行与验证](../../apps/mcp/README.md) · [stdio 测试](../../tests/test_mcp.py) · [HTTP 测试](../../tests/test_mcp_http.py) · [数据库集成测试](../../tests/test_evaluations.py) · [工具交付顺序](../plan/release_1.0.2/tools.md)
