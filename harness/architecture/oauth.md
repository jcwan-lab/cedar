# CEDAR 内置 OAuth 授权服务

**内置 OAuth 已可在本机调用 MCP，并按每次授权单独撤销。** 本阶段沿用 `d103_oauth`，本机开发与测试库已完成同步，其他共享/远程环境未改动。外部签发方与内置模式互斥，详见 [MCP 架构](mcp.md)。

## 在本机验证一次预注册

使用已迁移到 `d103_oauth` 的独立开发库。管理命令与 API 应使用相同的 `CEDAR_DATABASE_URL`。只给能保管密钥的可信应用注册，回调地址换成该应用实际控制的地址。

```sh
uv run --locked python -m apps.api.cmd register-oauth-client \
  --client-id local-host --name "Local MCP Host" \
  --redirect-uri http://127.0.0.1:9911/callback \
  --secret-file "$HOME/.cedar-local-host.secret"
```

预期输出应用标识和 `cedar.read`。密钥写入新建的 0600 文件，数据库只存摘要。将密钥交给客户端的凭据存储，勿提交到仓库。已有文件或重复 ID 会使注册失败。多个回调可重复传入 `--redirect-uri`，最多 16 个。允许 HTTPS 或本机回环 HTTP，禁用通配符和片段。按 [RFC 9700 §2.1](https://www.rfc-editor.org/rfc/rfc9700.html#section-2.1) 精确匹配，CEDAR 也固定回环端口。

先安装 Web 依赖并构建页面。已有依赖时可跳过第一条。成功后可看到 `apps/web/dist/index.html` 和 `assets/`。

```sh
npm --prefix apps/web ci
npm --prefix apps/web run build
```

保持 `CEDAR_MCP_OAUTH_CONFIG` 为空，在仓库根目录启动本机 API。内置签发方只接受回环地址，配置值不带路径和末尾斜杠。

```sh
CEDAR_MCP_HTTP_ENABLED=true CEDAR_OAUTH_ISSUER=http://127.0.0.1:8000 \
  uv run --locked uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

## 跟踪一次请求

1. Host 内的 MCP Client 请求 `POST /mcp`，收到 401。跟随响应头读取 `/.well-known/oauth-protected-resource/mcp`，再读取 `/.well-known/oauth-authorization-server`。后者声明 S256 和 `client_secret_post`，不提供动态注册。
2. 客户端生成 PKCE 验证值并保留原文。浏览器打开 `GET /authorize`，携带 `client_id`、精确的 `redirect_uri`、`response_type=code`、`scope=cedar.read`、`resource=http://127.0.0.1:8000/mcp`、`code_challenge_method=S256` 和 43 字符的 `code_challenge`。用 `state` 关联会话。不要把密钥放进 URL。
3. [路由](../../apps/api/routers/oauth/authorization.py)先检查本机来源和原始回调拼写。SDK 通过 [Provider](../../apps/api/services/oauth/provider.py) 读取客户端并比对回调。未知客户端或回调不匹配直接返回 400。只有已核实的回调才可接收协议错误。
4. Provider 检查资源、权限和挑战值格式。[服务层](../../apps/api/services/oauth/clients.py)在事务中再次核对客户端并保存请求。浏览器收到 302 和仅限该请求路径的 HttpOnly Cookie。浏览器访问 `/oauth/consent/{request_id}` 时加载 Web 页面。JSON 请求仍可查询 `pending`。请求五分钟后过期，换浏览器、撤掉回调或重复处理均返回 404。
5. [Web 入口](../../apps/web/src/app/App.tsx)调用 `/api/auth/session`。没有会话时显示原登录页，通过 `/api/auth/login` 登录后保留当前路径。已有会话则直接显示[授权页](../../apps/web/src/features/auth/ConsentPage.tsx)。请使用与签发方一致的主机名，localhost 和 127.0.0.1 的浏览器 Cookie 不共享。
6. 页面请求同一路径下的 `GET /details`，核对应用名、ID、账号、权限、资源、期限和完整回调。绑定 Cookie 证明浏览器持有这次请求，Web 会话证明当前账号。页面禁止嵌入框架，响应不缓存。缺少构建产物时页面返回 503，构建后重启本机 API。
7. 用户点击按钮，页面向同一路径下的 `POST /decision` 提交 `decision` 和页面展示的 `user_id`。前端自动附加 CSRF 请求头。[路由](../../apps/api/routers/oauth/consent.py)检查同源、Web 会话和 CSRF，拒绝 Bearer。账号 ID 仅用于检测切换，实际身份取自服务端会话。

## 一次决定如何落库

[决定事务](../../apps/api/services/oauth/consent.py)锁定请求和客户端，复核有效期、回调、权限、资源与浏览器绑定。只有未处理请求可以继续。事务提交后清除本次绑定，前端通过 `location.replace` 返回登记地址。客户端应核对原始 `state`，回调接收方必须真实可用，示例端口 9911 需要客户端自行监听。

| 决定 | 数据库变化 | 回调 |
| --- | --- | --- |
| 允许 | 记录账号和决定时间，创建有效期 30 天的 Grant，保存有效期 60 秒的授权码摘要 | `code` 和原有 `state` |
| 拒绝 | 仅记录账号和决定时间，既有授权不受影响 | `error=access_denied` 和原有 `state` |

期限是本机开发默认值。签发失败时整个事务回滚。网络中断时页面不自动重试，避免重复授权。回调地址不得预置 `code`、`state`、`error` 等响应参数。正常业务查询参数会保留。

## 客户端如何兑换和刷新

例如 Alice 允许应用只读访问。客户端核对回调的 state 后，在 60 秒内用原始 PKCE 验证值和授权码换取访问令牌 A1 与刷新令牌 R1。需要续期时提交 R1，保存新返回的 A2 和 R2，丢弃 R1。

两个请求均使用 `POST /token` 和 `application/x-www-form-urlencoded`，在表单中传入 `client_id`、`client_secret` 和原始 `resource`。只在客户端安全存储中处理凭据，禁止写入 URL、日志或模型上下文。

| grant_type | 额外表单字段 | 服务端处理 |
| --- | --- | --- |
| `authorization_code` | `code`、原始 `redirect_uri`、`code_verifier` | 检查原文回调，SDK 验证 S256，事务内条件更新未消费授权码并签发首对令牌 |
| `refresh_token` | `refresh_token`，可选 `scope=cedar.read` | 锁定 Grant 再读取旧令牌，标记轮换，创建唯一后继 |

验证值只能使用 43 至 128 个 ASCII 字母、数字或 `-._~`。客户端必须保留发起授权时的验证值。传入挑战值本身无法兑换。成功响应包含 `access_token`、`token_type=Bearer`、`expires_in`（秒）、`scope` 和 `refresh_token`。客户端凭据错误返回 401，过期、错误 PKCE 和已消费的授权码返回 400。签发失败会回滚消费或轮换。

**每份授权只能串行刷新。** 同一授权码第二次兑换会失败。重用已轮换的 R1 会触发[刷新重放处理](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.14.2)，撤销该 Grant 和全部后继刷新令牌。两个并发刷新请求中即使有一个成功，另一个仍会触发撤销。响应丢失且无法确认是否已轮换时，重新发起授权。不要自动重试旧凭据。

## 签名、公钥与有效期

[签名服务](../../apps/api/services/oauth/signing.py)用 RS256 签发 `typ=at+jwt` 的访问令牌。通过授权服务元数据的 `jwks_uri` 获取 `/oauth/jwks` 公钥。只信任配置的签发方，按 kid 选取公钥，限定 RS256，校验签名、类型、时间、签发方和受众。签发方使用元数据里的完整 issuer（包括末尾斜杠），aud 为申请的 MCP 地址。

访问令牌最长 15 分钟。刷新令牌随 Grant 到期，轮换不会延长原有的 30 天。访问令牌同样不能超过授权期限。令牌包含用户 sub、client_id、scope、grant_id 和唯一 jti。撤销不会改变已签发 JWT 的签名。MCP 每次请求查询 Grant，因此无需等待 JWT 过期即可阻止后续访问。

默认只在本机单进程开发时使用启动生成的临时 RSA 密钥，重启会更换公钥。需要稳定签名时，将 `CEDAR_OAUTH_SIGNING_KEY_FILE` 指向仓库外、仅服务账号可读的未加密 RSA 私钥 PEM 文件（至少 2048 位）。多进程需共享同一密钥。指定文件不可用时启动失败。当前只发布一把公钥，未实现多密钥过渡。

## 管理和撤销一次授权

例如 Alice 先后两次授权同一个工具客户端。她只想断开第一次连接，可按授权时间和编号核对记录。撤销第一份 Grant 后，第二份仍可用。退出 Web 登录不会自动撤销任何一份授权。

1. 内置模式下打开 Web 侧栏「已授权应用」，或直接访问签发方的 `/oauth/grants`。未登录时先完成 Web 登录。页面和 API 都在签发方同源地址提供。
2. [管理页](../../apps/web/src/features/auth/GrantsPage.tsx)调用 `GET /oauth/grants/list?offset=0`。每页至多 20 条，只显示本人在当前 MCP 资源下未过期、未撤销的授权。已停用客户端仍可清理。列表不含密钥或令牌。
3. 选择「撤销」再确认。[管理路由](../../apps/api/routers/oauth/grants.py)处理 `DELETE /oauth/grants/{grant_id}`，校验同源、Web 会话与 CSRF。撤销本人授权返回 204，重复操作同样返回 204。其他用户或资源的授权返回 404。

### 客户端主动断开

客户端通过授权服务元数据的 `revocation_endpoint` 发现 `POST /revoke`，使用 URL 编码的表单提交 `client_id`、`client_secret`、`token`。可附加 `token_type_hint`，取值为 `access_token` 或 `refresh_token`。凭据只在客户端与授权服务之间传递。

[SDK 路由](../../apps/api/routers/oauth/authorization.py)要求机密客户端认证。凭据错误返回 401。认证成功后，对有效、未知、已撤销或不属于该客户端的令牌均返回空的 200，避免透露令牌状态。只有找到属于当前客户端的令牌才会撤销对应授权。参见 [RFC 7009 §2.2](https://www.rfc-editor.org/rfc/rfc7009.html#section-2.2)。

Web 撤销、客户端撤销和刷新重放都复用 [revoke_locked](../../apps/api/services/oauth/grants.py)。它与刷新、兑换使用同一行锁，在一个事务中标记 Grant 和关联的全部刷新令牌。已提交的撤销阻止新的请求和兑换，不会中断已通过鉴权的在途调用。

### MCP 每次请求如何确认身份

客户端每次向 `/mcp` 提交 Bearer 访问令牌。[本机验证器](../../apps/api/services/oauth/signing.py)使用同一进程的公钥检查 RS256、kid、类型、签发方、受众、有效期和必需声明。[授权查询](../../apps/api/services/oauth/grants.py)按 grant_id、sub、client_id、resource、scope 匹配未过期且未撤销的记录，并要求用户和应用处于启用状态。只有用户 UUID 被传给工具。

使用错误凭据、过期令牌或已撤销授权时返回 401，数据库暂不可用时返回 503。认证通过后，`inspect_attempt` 仍检查工作区、模块和目录权限。只取消目录访问时，请求可以成功抵达工具，但结果不再包含样本证据。

## 从 Alice 的一次授权理解五张表

假设 Alice 想让 ChatGPT 读取她可以访问的评估。下面用这个场景说明数据关系。

1. 管理员先登记 ChatGPT 的应用标识、客户端密钥摘要和允许的回调地址，生成一个 **Client**。同一个 Client 可以服务多名用户。
2. Alice 点击连接，系统建立一个短期 **AuthorizationRequest**，记录回调地址、申请的资源与权限、浏览器绑定摘要和 PKCE 挑战值。此时她可能尚未登录。
3. Alice 登录后，已有的 Web Session 证明当前操作人的身份。拒绝时只标记请求已经处理。同意时，在同一事务中创建 **Grant**、关联请求并签发一次性 **AuthorizationCode**。
4. 客户端提交授权码和 PKCE 验证值换取令牌。服务端原子地消费授权码，签发短期访问令牌并保存首个 **RefreshToken** 的摘要。
5. 访问令牌到期后，客户端用刷新令牌 R1 换取新令牌。R1 标记为已轮换，R2 的 `previous_id` 指向 R1。它们属于同一份 Grant。

```text
Alice ─── Web Session         浏览器登录
  │
  └── Grant G1 ── Client      Alice 对该应用的一次授权
        ├── 已同意的 Request ── Code
        └── R1 ← R2 ← R3      箭头指向上一枚刷新令牌
```

退出登录只结束 Web Session。撤销授权会标记 G1，后续访问和刷新都要检查 G1。账号停用、工作区撤权和目录权限仍由 CEDAR 按请求复核。

## 代码与数据库约束

先读[用户和会话](../../apps/api/db/models/access.py)，再读[授权模型](../../apps/api/db/models/oauth.py)和[约束测试](../../tests/test_oauth_models.py)。

| 表 | 可验证的约束 |
| --- | --- |
| `oauth_clients` | 预注册机密客户端，回调列表非空。首版只允许 `cedar.read` |
| `oauth_authorization_requests` | 等待处理时没有决定时间和授权 ID。拒绝时有决定时间、无授权 ID。同意时两者都有，用户、应用、资源和权限须与 Grant 一致 |
| `oauth_grants` | 关联现有用户与客户端。每次同意对应独立授权，保存到期和撤销时间 |
| `oauth_authorization_codes` | 通过已同意请求的唯一 `grant_id` 取得回调地址和挑战值。每次授权至多关联一条授权码记录 |
| `oauth_refresh_tokens` | 同一授权至多一个根令牌、一条未轮换且未撤销的记录，每枚令牌至多有一个后继，禁止跨授权关联 |

授权码、刷新令牌和客户端密钥使用高熵随机值，表中只预留摘要列。PKCE 仅支持 S256。访问令牌使用携带授权 ID 的短期 JWT，不单独建表。

## 阅读顺序与保留约束

从[协议入口](../../apps/api/routers/oauth/authorization.py)到 [SDK Provider](../../apps/api/services/oauth/provider.py)，再看[兑换与轮换事务](../../apps/api/services/oauth/tokens.py)。重放检测先提交撤销，再返回 `invalid_grant`。删除授权请求会级联删除授权码，清理前要考虑授权码有效期及审计保留要求。授权存续期间保留旧刷新记录以识别重放。

## 迁移与回退

[迁移 d103_oauth](../../apps/api/db/migrations/versions/d103_oauth.py) 接在 `d102_workflow_tasks` 后，仅新增 OAuth 表及约束，不改写现有用户、会话或评估结果。

在专用空测试库中将 `CEDAR_DATABASE_URL` 与 `CEDAR_TEST_DATABASE_URL` 指向同一数据库，依次执行下面的验证。测试会在事务里执行回退与重建，仅限隔离测试库。

```sh
uv run --locked alembic upgrade head
uv run --locked alembic check
uv run --locked pytest -q tests/test_oauth_models.py tests/test_oauth_provider.py tests/test_oauth_tokens.py tests/test_oauth_grants.py
```

预期无待生成迁移，模型、Provider 与令牌测试全部通过。已有 OAuth 客户端时回退会主动中止，保留授权数据。共享环境变更前由维护者评审。

| 已有环境同步记录 | 数据库版本 | 验证结果 |
| --- | --- | --- |
| 本机开发库（`cedar`） | `d103_oauth` | `alembic check` 无差异，既有评估任务与执行数据逐字段一致；`local-host` 本地 MCP SDK Host 完整 OAuth 授权、调用、轮换与撤销联调通过 |
| 本机测试库（`cedar_test`） | `d103_oauth` | `alembic check` 无差异，OAuth 与评估集成测试 59 项全部通过 |
| 其他共享/远程环境（待同步） | | |
