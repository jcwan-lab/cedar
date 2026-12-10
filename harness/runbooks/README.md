# Web 显示 API 无法连接，怎么查？

先从仓库根目录运行：

```sh
uv run python -m apps.cli health
```

CLI 直接请求 API。成功时输出 `{"status": "ok"}`，据此选择下一步。

- **CLI 也失败**：按 [API 说明](../../apps/api/README.md)检查进程、主机和端口。实际地址与默认值不同时，用 `--api-url` 指定目标。
- **CLI 成功，页面仍失败**：查看浏览器中 `/api/health` 的响应，与 [Vite 代理目标](../../apps/web/vite.config.ts)对照。

刷新页面确认连接恢复。在排障记录中注明环境、命令，以及直接访问和经过代理时各自的结果。
