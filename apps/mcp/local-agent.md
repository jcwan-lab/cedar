# 在本机启动 CEDAR MCP 并接入个人 Agent

CEDAR 1.0.2 只支持用户自己的本地 Agent 直连本机 MCP 服务。对话、模型选择和工具调用由客户端负责。CEDAR 提供用户授权和只读查询，没有项目级 Agent，也不会代为重跑评估。

本指南用 Codex CLI 演示 Streamable HTTP 和内置 OAuth。其他客户端的要求见文末。**如果服务和个人配置都已就绪，直接从[登录与验证](#登录与验证)开始。**

```text
本机 Agent → 内置 MCP Client → http://127.0.0.1:8000/mcp → CEDAR 权限检查 → 业务查询
                   ↕
             本机浏览器登录 CEDAR 并确认授权
```

只在本机回环地址上操作。不要接入反向代理、隧道或公网。Agent 可能把工具结果发给它使用的模型，联调请选用可共享的测试数据。

## 1. 准备本机服务

按[本地开发说明](../../dev/README.md)准备 uv、Node.js、PostgreSQL 和可登录的 CEDAR 账号。为账号配置测试工作区、评估模块和相关目录的读取权限。追溯版本还需要数据集权限。以下服务端命令在仓库根目录执行。

先确认 `.env.local` 的 `CEDAR_DATABASE_URL` 指向已备份的独立本机开发库，当前终端也没有同名变量覆盖它。停止使用该库的旧服务后，安装依赖、迁移到 `d103_oauth` 并构建授权页面。已完成的步骤可跳过。

```sh
uv sync --locked
uv run --locked --env-file=.env.local alembic upgrade head
npm --prefix apps/web ci
npm --prefix apps/web run build
```

首次启用内置 OAuth 时，在仓库外生成签名私钥。已有私钥请复用，避免覆盖。

```sh
(
  umask 077
  mkdir -p "$HOME/.config/cedar"
  key="$HOME/.config/cedar/local-oauth-signing.pem"
  if [ ! -e "$key" ]; then
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$key"
  fi
  printf 'CEDAR_OAUTH_SIGNING_KEY_FILE=%s\n' "$key"
)
```

将输出的路径配置和下列选项合并进 `.env.local`，保留数据库等已有配置。清空外部签发方配置 `CEDAR_MCP_OAUTH_CONFIG`，不要传入 stdio 会话令牌。私钥只留在服务端。

```dotenv
CEDAR_MCP_HTTP_MODE=local
CEDAR_MCP_HTTP_ENABLED=true
CEDAR_OAUTH_ISSUER=http://127.0.0.1:8000
CEDAR_MCP_OAUTH_TOOLS=inspect_attempt,list_workspaces,list_workflow_tasks,summarize_report,trace_version,compare_runs
```

最后一行显式开放六个只读工具。省略该行时默认只有 `inspect_attempt`。配置改动后重启 API 即可，MCP 挂载在同一进程。

```sh
./dev/start.sh api
```

保持服务运行，在另一终端检查未登录请求。

```sh
curl --noproxy '*' -i -X POST http://127.0.0.1:8000/mcp
```

预期返回 `401`，并且 `WWW-Authenticate` 包含 `resource_metadata`。浏览器直接打开该地址使用 GET，返回 `405` 属于预期行为。

## 2. 在个人客户端登记服务地址

在用户级 `~/.codex/config.toml` 合并以下配置。若设置过 `CODEX_HOME`，请使用该目录中的配置。已有同名表就修改原表，检查项目配置没有覆盖它。示例使用空闲回环端口 47659。

```toml
[mcp_servers.cedar]
url = "http://127.0.0.1:8000/mcp"
enabled = true
scopes = ["cedar.read"]
startup_timeout_sec = 20

[mcp_servers.cedar.oauth]
client_id = "codex-local"
callback_port = 47659
resource = "http://127.0.0.1:8000/mcp"
```

首次预注册前，在任意目录运行以下命令，让 Codex 生成授权地址。

```sh
codex mcp login cedar --no-browser
```

这一步只核对地址。**不要打开或分享授权链接。** 在本机查看其中的 `redirect_uri` 参数，将 URL 编码还原（如 `%3A` 对应 `:`，`%2F` 对应 `/`），然后按 Ctrl+C 结束。上述配置在本机得到 `http://127.0.0.1:47659/callback/htDlQS7jDKJy`。如果不同，在接下来两处都换成实际完整地址。更改服务 URL、端口或客户端版本后重新核对。

## 3. 在 CEDAR 预注册客户端

客户端配置告诉 Agent 去哪里连接。预注册则告诉 CEDAR 允许哪个应用接收回调。每个客户端只需注册一次。已有相同注册和密钥时跳过此命令。

```sh
uv run --locked --env-file=.env.local python -m apps.api.cmd register-oauth-client \
  --client-id codex-local --name 'Codex Local' \
  --redirect-uri 'http://127.0.0.1:47659/callback/htDlQS7jDKJy' \
  --secret-file "$HOME/.config/cedar/codex-local.secret"
```

成功后会提示已注册 `cedar.read`，密钥写入仅本人可读写的新文件。命令拒绝重复 ID 或覆盖已有文件。

将个人配置文件权限设为仅本人可读写（默认路径执行 `chmod 600 ~/.codex/config.toml`）。用本地编辑器把下面两行加入已有的 `[mcp_servers.cedar.oauth]` 表内。用刚生成的客户端密钥内容替换占位符。不要填写文件路径、用户密码或签名私钥，也不要把密钥放进聊天、仓库或命令行。

```toml
callback_url = "http://127.0.0.1:47659/callback/htDlQS7jDKJy"
client_secret = "<仅在本机替换>"
```

## 登录与验证

在任意目录执行，先确认传输为 `streamable_http`、URL 与上文一致，再登录。不要分享完整配置输出。

```sh
codex mcp get cedar
codex mcp login cedar
```

1. 在浏览器登录 CEDAR，确认当前账号、应用名称和只读范围。已有登录会话时可能直接出现确认页。
2. 允许后，浏览器回到本机 Codex。客户端用授权码和 PKCE 验证信息换取令牌。拒绝则不会建立新授权。
3. 新建 Codex 会话，输入 `/mcp` 检查 cedar。按本指南配置应发现六个工具。试着提出下面的问题，并检查实际调用记录及返回的 ID。

> 请用 CEDAR 列出我能访问的工作区。让我选择工作区后，查找最近的评估任务，解释最新一次执行的状态，并列出任务 ID、执行 ID 和判断依据。没有任务就停止。

预期依次调用 `list_workspaces`、`list_workflow_tasks`、`inspect_attempt`。可再询问报告摘要、冻结数据集版本，或比较两个不同任务的最新执行。工具可见不代表有权读取所有记录。

## 断开与排查

在 [CEDAR 已授权应用](http://127.0.0.1:8000/oauth/grants) 撤销对应授权，旧令牌下次访问应返回 401。执行 `codex mcp logout cedar` 清除客户端登录状态。已进入对话的内容不会因撤销而消失。

| 现象 | 优先检查 |
| --- | --- |
| 连接失败或 POST 返回 404 | API 是否启动、是否读取了正确的 `.env.local`、HTTP 开关是否开启 |
| 401 但没有资源元数据 | 检查内置签发方是否启用，避免误用 CLI 会话模式 |
| 授权页打不开或回调失败 | 检查 Web 构建产物、端口占用和预注册地址，保持 `127.0.0.1`、路径及端口逐字一致 |
| 只有一个工具 | 检查服务端工具列表并重启 API，移除客户端的单工具过滤，重新建立会话 |
| 能发现工具却查不到数据 | 确认登录账号、工作区成员身份、模块及目录权限，并核对测试库是否有数据 |

## 使用其他本地 Agent

选择支持 Streamable HTTP 的本机客户端，用它自己的回调地址和独立客户端 ID 完成预注册。内置 OAuth 要求授权码模式、S256 PKCE、`client_secret_post`、`cedar.read` 和指向完整 MCP URL 的 `resource`。仅支持动态注册的客户端无法直接套用本流程。若客户端能启动本机 Python 子进程，也可参考 [stdio 接入](README.md#通过-stdio-连接)。

更多细节见 [Codex MCP 配置](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)、[授权流程](../../harness/architecture/oauth.md)和 [MCP 工具调用链](../../harness/architecture/mcp.md)。
