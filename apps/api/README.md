# CEDAR API

[main.py](main.py) 创建 FastAPI 应用并定义 HTTP 路由。Web 和 CLI 都通过 HTTP 访问此服务。

可选的[本机 MCP 入口](../mcp/README.md)与 API 共用进程。默认关闭，启用后使用独立 ASGI 路由 `/mcp`，不加入 REST OpenAPI。

本机内置授权服务通过 `python -m apps.api.cmd register-oauth-client` 预注册应用。启用内置签发方后，Web 会话响应中的 `oauth_grants_url` 指向个人授权管理页。详见[注册、启动和验证步骤](../../harness/architecture/oauth.md)。

## 启动与检查

从仓库根目录执行：

```sh
uv sync --locked
./dev/start.sh api
```

**确认启动成功。** 请求 `GET /api/health`，预期返回 `{"status":"ok"}`。

要交互式查看或调用接口，打开 [Swagger UI](http://127.0.0.1:8000/docs)。机器可读的 OpenAPI 描述位于 `/openapi.json`。

接口测试从仓库根目录运行 `uv run pytest tests/test_health.py`。
