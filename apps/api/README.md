# CEDAR API

[main.py](main.py) 创建 FastAPI 应用并定义 HTTP 路由。Web 和 CLI 都通过 HTTP 访问此服务。

## 启动与检查

从仓库根目录执行：

```sh
uv sync --locked
./dev/start.sh api
```

**确认启动成功。** 请求 `GET /api/health`，预期返回 `{"status":"ok"}`。

要交互式查看或调用接口，打开 [Swagger UI](http://127.0.0.1:8000/docs)。机器可读的 OpenAPI 描述位于 `/openapi.json`。

接口测试从仓库根目录运行 `uv run pytest tests/test_health.py`。
