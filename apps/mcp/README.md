# CEDAR MCP Server

首次接入请看[本机启动、客户端注册与授权指南](local-agent.md)。1.0.2 由用户自己的本地 Agent 直连，CEDAR 不提供项目级 Agent。

**本机有两种连接方式。** Host 能启动 Python 子进程时可用 stdio。已有 FastAPI 服务时可按需开启 Streamable HTTP，客户端无需直接连接数据库。两种入口共用工具和业务权限，远程 OAuth 尚未开放。

[工具清单与开发顺序](../../harness/plan/release_1.0.2/tools.md)列出六个已实现工具。集成测试注入完整清单，默认进程只注册诊断。诊断接收 `workspace_id`、`task_id` 和可选的 `attempt_id`，旧参数 `run_id` 仍可用。

## 通过本机 Streamable HTTP 连接

确认开发数据库已完成[工作流迁移](../../harness/architecture/runner.md)，从仓库根目录运行以下命令。

```sh
uv sync --locked
CEDAR_MCP_HTTP_ENABLED=true ./dev/start.sh api
```

服务监听 `127.0.0.1:8000`。在另一个终端运行 `curl -i -X POST http://127.0.0.1:8000/mcp`。未带凭据预期为 401。移除开关并重新启动后预期为 404。原有 `/api/health` 在两种情况下均应返回 200。

1. 在可信的本机 MCP Client 中选择 Streamable HTTP，地址填 `http://127.0.0.1:8000/mcp`。只连接隔离开发环境，不做公网映射或代理转发。
2. 未设置 OAuth 配置文件和内置签发方时，通过客户端的安全配置给每个请求设置 `Authorization: Bearer <CLI 会话令牌>`。使用该开发库签发的有效 CLI 会话。HTTP 入口不读取进程令牌、Cookie 或查询参数。不要将凭据写入命令行、聊天、源码或工具参数。
3. 默认配置下初始化后执行 `tools/list`，应只发现 `inspect_attempt`。用本人可访问的 `workspace_id`、`task_id` 和可选的 `attempt_id` 调用，核对返回的执行 ID。
4. 端点支持 POST 响应内的 SSE 事件流。独立 GET 和 DELETE 返回 405。非本机请求、转发头或非同源 Origin 返回 403，非法 Host 返回 421。客户端若自动附加其他 Origin，请改用直连的本机客户端。

## 在本机启用六个只读工具

本机内置 OAuth 模式下，可在未跟踪的 `.env.local` 中添加以下设置，重启 API 后在新会话检查 `tools/list`。

```dotenv
CEDAR_MCP_OAUTH_TOOLS=inspect_attempt,list_workspaces,list_workflow_tasks,summarize_report,trace_version,compare_runs
```

此列表对该实例的所有内置 OAuth 客户端生效。移除设置可恢复单工具默认值。重复、未知、非只读工具或不匹配的认证模式会阻止启动。客户端的工具过滤仍可进一步缩小范围。既有 `cedar.read` 和业务权限校验保持生效。

## 远程配置离线检查

默认 `CEDAR_MCP_HTTP_MODE=local`，HTTP 开关独立且默认关闭。保持代理与来源列表为空。即使选择本机 OAuth，所有 HTTP 请求仍须回环直连。

在仓库根目录用下面的命令检查一组候选配置。先将示例密钥路径替换为仓库外可读的测试 RSA 私钥（PEM、未加密、至少 2048 位）。命令中的设置只对检查进程生效，无需创建 DNS 记录、启动 Nginx 或连接数据库。

```bash
CEDAR_MCP_HTTP_MODE=remote \
CEDAR_MCP_HTTP_ENABLED=true \
CEDAR_OAUTH_ISSUER=https://mcp.example.test \
CEDAR_MCP_TRUSTED_PROXIES=127.0.0.1 \
CEDAR_MCP_ALLOWED_ORIGINS=https://mcp.example.test \
CEDAR_COOKIE_SECURE=true \
CEDAR_OAUTH_SIGNING_KEY_FILE=/path/to/test-signing.pem \
.venv/bin/python -m apps.api.cmd.check_mcp_http
```

成功时显示 `Remote MCP configuration valid. Remote serving remains disabled.`。检查只验证配置和密钥可加载性。以 remote 启动 FastAPI 会中止整个 API 进程，请勿写入当前服务环境。

- 内置签发方使用小写 HTTPS 域名，可带非默认端口。省略路径和结尾斜线。清空外部 OAuth 配置 `CEDAR_MCP_OAUTH_CONFIG` 与 stdio 凭据 `CEDAR_MCP_SESSION_TOKEN`。
- 两个列表均用逗号分隔，不允许重复、空项或通配符。只填直连代理的具体 IP。浏览器来源须包含签发方站点，与 REST CORS 配置分开。
- 保持远程启动限制，见[本机验收计划](../../harness/plan/release_1.0.2/remote-mcp.md)。

## 本机联调 OAuth

预注册客户端并启用授权时，按[内置授权服务](../../harness/architecture/oauth.md)设置 `CEDAR_OAUTH_ISSUER`。此模式可在本机登录，并允许或拒绝请求。客户端可在 `/token` 兑换授权码和轮换刷新令牌。相同授权的刷新必须串行，重放旧令牌会撤销整份授权。

客户端为每次 `POST /mcp` 设置 Bearer 访问令牌。授权有效时，`tools/list` 返回已启用的工具，默认只有 `inspect_attempt`。在「已授权应用」撤销本次连接后，重试应返回 401，刷新应返回 `invalid_grant`。客户端也可以通过元数据发现 `/revoke`。

### 使用外部签发方

以下配置与内置模式互斥。

CEDAR 在这里充当资源服务器。外部授权服务器负责用户登录、授权及签发访问令牌。当前只接受单个签发方，适用于有测试授权服务器的开发者。没有授权服务器时可以继续使用前面的 CLI 会话模式。

在仓库外创建仅由可信管理员维护的 JSON 文件。以下为占位值，需替换为测试环境中的签发方、公钥集地址、外部用户标识和对应的 CEDAR 用户 UUID。绑定配置决定访问身份，不能允许普通调用方修改。

```json
{
  "resource": "http://127.0.0.1:8000/mcp",
  "issuer": "https://issuer.example.org",
  "jwks_uri": "https://issuer.example.org/keys",
  "bindings": [
    {"subject": "external-alice", "user_id": "11111111-1111-4111-8111-111111111111"}
  ]
}
```

启动时指定文件路径。

```sh
CEDAR_MCP_HTTP_ENABLED=true CEDAR_MCP_OAUTH_CONFIG=/path/to/local-oauth.json ./dev/start.sh api
```

- 配置文件路径非空时，HTTP 仅接受 OAuth 令牌。文件无法读取、绑定为空或同一 subject 重复时启动失败。修改绑定后需重启。不要把令牌、客户端密钥或私钥放在文件中。
- `curl -i -X POST http://127.0.0.1:8000/mcp` 应返回 401，响应头 `WWW-Authenticate` 包含资源元数据 URL 和 `cedar.read`。
- `curl http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp` 应返回资源地址、授权服务器和支持的权限范围，不返回绑定信息。
- 本机客户端应请求面向该 `resource` 的 JWT 访问令牌，每次 POST 通过 Bearer 头发送。当前配置要求 RS256、`kid`、`typ=at+jwt` 或 `application/at+jwt`、精确的 `iss`、单一 `aud`、`sub`、`iat`、`exp` 和 `cedar.read`。签发方和资源路径须精确匹配，包括尾斜杠。仅绑定代表用户的 subject。
- 令牌无效返回 401。权限范围不足、账号未绑定或停用返回 403。公钥服务连接失败且无有效缓存时返回 503。认证成功后仍需满足模块和目录权限。

外部模式未联调真实第三方授权服务器的登录流程，也未实现外部令牌即时撤销查询。使用短期测试访问令牌。停用本地账号会在后续请求中生效，退出 CLI 会话不会撤销外部签发的令牌。

## 通过 stdio 连接

在仓库根目录执行 `uv sync --locked` 安装开发依赖。将可信本地 Host 的工作目录设为仓库根目录，命令设为 `uv`，参数依次为 `run --locked python -m apps.mcp`。手动启动时进程会等待协议输入。

由启动环境安全注入以下配置，避免把凭据放进命令行、仓库、工具参数或对话。

| 环境变量 | 用途 |
| --- | --- |
| `CEDAR_DATABASE_URL` | 指向已迁移的本地 CEDAR 开发库，未指定时沿用 API 的数据库默认值 |
| `CEDAR_MCP_SESSION_TOKEN` | 该库中有效的 CLI 会话令牌。只接受 CLI 类型，不自动读取 CLI 缓存或浏览器 Cookie |
| `CEDAR_DB_ECHO` | 保持关闭，避免 SQL 日志干扰标准输出 |

每个 stdio 进程代表一个用户。只向可信进程提供数据库访问权。未配置会话时仍可发现工具，读取数据会被拒绝。更换令牌后重启进程。远程多用户 OAuth 接入尚未实现。

## 如何读代码

按 [MCP 架构与调用流程](../../harness/architecture/mcp.md) 阅读启动入口、工具注册、身份解析和数据库查询。

## 验证

运行 `uv run --locked pytest -q tests/test_mcp_http.py tests/test_mcp_oauth.py` 验证开关、请求来源、协议协商、授权发现和令牌校验。测试不需要数据库连接。

在仓库根目录执行 `uv run --locked pytest -q tests/test_mcp.py` 可验证工具发现、非法输入、无凭据拒绝及证据裁剪，无需数据库。

[评估集成测试](../../tests/test_evaluations.py) 会清空测试表。仅在 `CEDAR_TEST_DATABASE_URL` 指向已迁移的专用测试库时运行 `uv run --locked pytest -q tests/test_evaluations.py`，验证 stdio 和 HTTP 诊断结果一致、两个用户并发时权限隔离、目录撤权及会话注销后拒绝读取。
