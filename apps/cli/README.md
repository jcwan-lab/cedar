# CEDAR 命令行客户端

CLI 通过 HTTP 调用 CEDAR API。当前提供 `health` 命令，适合在终端或脚本里检查后端是否可用。

## 从部署站点下载

在 CEDAR 导航中选择 CLI（`/cli`），下载 `cedar-cli.py`。在下载目录打开终端，使用 Python 3.12 或 3.13 运行；页面展示的 `--api-url` 已指向当前站点。macOS/Linux 使用 `python3`，Windows 可使用 `py -3`。下载文件只使用标准库。[发布与分发说明](../../deploy/README.md)

## 从源码使用

先按 [API 说明](../api/README.md)启动服务，从仓库根目录执行：

```sh
uv run python -m apps.cli --help
uv run python -m apps.cli health
uv run python -m apps.cli health --api-url http://127.0.0.1:8000
```

`--api-url` 接受 HTTP 或 HTTPS 基础地址。

- **成功**：输出 `{"status": "ok"}`，退出码为 0。
- **连接失败或响应异常**：诊断信息写入标准错误，退出码为 1。
