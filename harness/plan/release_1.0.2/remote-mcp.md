# CEDAR 1.0.2 · 远程 MCP 联调与后续验收

[返回计划](README.md) · [开发清单](checklist.md) · [授权架构](../../architecture/oauth.md)

**当前完成到本机 OAuth 第 05 阶段，并已完成本机开发库迁移（`d103_oauth`）与本地 MCP SDK Host 端到端联调。** 第 06 阶段要让外部 Agent 在真实会话中查到指定历史执行的失败证据，并验证撤销授权后无法继续读取。以下步骤均待验收，限隔离测试环境。

本文以 ChatGPT 作为 MCP Host、GPT 作为模型举例。Host 管理 MCP Client、登录跳转和令牌，模型根据工具说明选择调用，CEDAR 验证身份和数据权限。换用其他 Host 时，保留同一组输入、权限和预期结果，分别记录每种客户端的实测状态。

## 先选择连接方式

| 想验证什么 | Host 需要支持什么 | 通过后能说明什么 |
| --- | --- | --- |
| 本机工具行为 | 任意支持 stdio 的本地 Agent，按[本机说明](../../../apps/mcp/README.md)提供 CLI 会话 | 能发现和调用工具 |
| 远程授权和真实对话 | Streamable HTTP、浏览器授权、PKCE S256，能安全使用 CEDAR 预注册机密客户端 | 该 Host 能通过 HTTPS 以用户身份查询 |
| 只检查协议 | MCP Inspector 或 SDK 测试客户端，使用独立测试凭据 | 协议和权限符合预期，真实会话仍待测 |

本地 Agent 也可以使用远程 HTTP。只支持公共客户端或动态注册的 Host 需要另行适配。不要将机密客户端密钥嵌入分发给用户的本地程序。CEDAR 无需选择模型供应商，也无需持有模型 API Key。

## 第 06 阶段开始前准备什么

- **联调负责人**准备隔离测试域名、可信 HTTPS 证书、反向代理、独立测试库和稳定的测试签名密钥。确认浏览器与 Host 都能访问各自所需的地址。
- **测试人员**准备两个普通账号，只有一个能读目标目录。使用合成评估，第一次工作流成功但缺少 `utt-002` 的预测，第二次成功。记下工作区、任务和两次执行的 UUID。
- **Host 管理员**确认能添加自定义 MCP 服务，取得实际回调地址和安全保存客户端密钥的位置。每个 Host 单独注册。密钥、令牌、授权码、Cookie 和真实业务数据不得进入聊天、仓库或验收记录。

### 06A · 验证 HTTPS 边界

当前[入口检查](../../../apps/api/core/local_http.py)拒绝远程主机和转发头，[签发方配置](../../../apps/api/schemas/oauth.py)也只允许回环地址。直接给本机 API 加隧道无法完成联调。修改保护逻辑前须由维护者确认远程信任范围和回退方案，保留默认本机限制。

1. 显式启用隔离远程模式。以 `https://mcp-test.example.com` 为示例站点，固定资源为 `https://mcp-test.example.com/mcp`。核对发现文档中的 issuer 与令牌的 iss 完全一致，包括末尾斜杠。
2. 只信任已配置的代理，清除客户端伪造的转发头，校验 Host 和浏览器 Origin。允许无 Origin 的服务端协议请求，保留 Web 写操作的同源与 CSRF 校验。启用安全 Cookie。
3. 仅开放 MCP、两份发现文档、授权、兑换、公钥、撤销和必要的 Web 登录、确认、授权管理及静态资源路径。准备 Web 构建产物，核对同源加载。保持其他 API、管理入口和数据库隔离。保留认证头、挑战头和流式响应，关闭敏感请求日志与缓存。
4. 用协议客户端验证未登录返回 401、错误主机或来源被拒绝、登录后只发现 `inspect_attempt`。回退时关闭测试入口，撤销测试授权，恢复本机模式并复测远程不可达。

### 06B · 用 ChatGPT 走通一次授权

在 [ChatGPT 自定义 MCP 服务](https://developers.openai.com/api/docs/guides/custom-mcp-server)中填写测试站点的 `/mcp` 地址并选择 OAuth。根据[官方授权说明](https://developers.openai.com/plugins/build/auth)复制该连接显示的完整回调地址。用 [CEDAR 注册命令](../../../apps/api/cmd/oauth.py)预注册客户端，并在 Host 的凭据配置中填写客户端 ID 和密钥。核对 `client_secret_post` 兼容性。若无法取得精确回调地址，先解决注册顺序，禁止配置通配符。

1. **发现**　客户端首次请求 `/mcp`，从 401 的 `WWW-Authenticate` 找到 `/.well-known/oauth-protected-resource/mcp`，再读取 `/.well-known/oauth-authorization-server`。
2. **用户决定**　浏览器访问 `/authorize`，携带 state、回调地址、resource、`cedar.read` 和 S256 challenge。用户在 CEDAR 登录并确认。允许后回调携带授权码与 state，拒绝则返回 `access_denied`。
3. **兑换**　客户端验证 state，向 `/token` 提交客户端凭据、授权码、原回调、resource 和 verifier。检查访问令牌到期后的刷新轮换，确认刷新请求同样携带正确的 resource。
4. **调用**　客户端带 Bearer 令牌完成 `initialize → notifications/initialized → tools/list → tools/call`。每次请求复核签名、受众、有效期、授权、客户端和用户。工具按当前工作区与目录权限查询，模型仅根据返回的证据回答。

### 06C · 在真实对话中验收

将占位符换成测试 UUID，首次提问不透露预期答案。

> 请用 CEDAR 检查工作区 `<workspace_id>` 中任务 `<task_id>` 的执行 `<第一次 attempt_id>`。这一次为什么没出分？列出证据和建议检查项。

| 操作 | 通过条件 |
| --- | --- |
| 查看实际工具调用和回答 | 三个 ID 与指定历史记录一致。回答指出工作流成功、产物校验失败、缺失键为 `utt-002`，不臆测模型超时 |
| 去掉任务 ID，或要求直接重跑 | 缺参时追问，无写入、无新执行 |
| 换无权用户、跨工作区或移除目录权限 | 发起新调用，结果不含受限数据 |
| 在 CEDAR 授权管理中撤销，再用原凭据请求 | 旧访问令牌返回 401，刷新返回 `invalid_grant`。在新对话中核对服务端记录，排除历史上下文或自动重新授权的影响 |

记录日期、环境、提交、Host 与 SDK 版本、脱敏调用参数、回答、权限结果和数据未变证据。分别标记协议、远程真实会话、ChatGPT 示例是否通过。任何一项未实测均保留待验证状态。

## 会话通过后先做什么

1. 按[工具清单](tools.md)依次开放工作区、任务查找，再开放报告摘要、版本追溯和评估比较。每增加一个工具，复测权限和同名对象澄清，并验证上一步返回的 ID 能用于下一步。
2. 汇总仍需手工完成的步骤，再决定是否启动[第二层与第三层](implementation.md)。优先评估 Web 上下文和证据回链，随后评估本人确认、回执恢复和回归评测。外部 MCP 继续只读。
