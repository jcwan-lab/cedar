# CEDAR 命令行客户端

除了传统的 Web 界面和 HTTP API，CEDAR 还提供零依赖的跨平台命令行客户端（CLI），通过 HTTP 调用后端 API，成功结果向 `stdout` 输出结构化 JSON，错误写入 `stderr` 并返回非 0 退出码。

这种设计非常契合用户本地的 **Agent** 能力：在人工通过 Web 完成精细标注与审核之外，可以把大量**非标注类**的数据管理工作交给本地 Agent——依托 Agent 的阅读、归纳与脚本编排能力，快速完成海量数据的检索筛选、抽检分析、版本核对、归集导出与评估巡检。

> **当前进度**：现已提供 `health` 命令用于终端或脚本检查后端是否可用，后续将随版本迭代逐步补齐登录、工作区、数据集与评估等业务子命令。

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
