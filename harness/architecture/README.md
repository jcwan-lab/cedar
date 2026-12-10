# 从功能找到代码

Web 和 CLI 都通过 HTTP 调用 API。例如，排查健康检查时，可以从界面或命令行的请求追到 API 的响应模型。

| 要查什么 | 从哪里开始 |
| --- | --- |
| 接口路径、请求与响应模型 | [FastAPI 入口](../../apps/api/main.py) · [接口测试](../../tests/) |
| 浏览器怎样读取接口 | [Web 页面](../../apps/web/src/main.tsx) · [本地代理配置](../../apps/web/vite.config.ts) |
| 命令行参数怎样变成请求 | [CLI 用法](../../apps/cli/README.md) · [命令实现](../../apps/cli/__main__.py) |
| 多个组件共同读写的数据格式 | [共享契约](../../packages/contracts/README.md) |

**后台执行与部署仍在规划中。** 两个目录分别记录预期职责。新增可运行的进程后，把入口和调用关系补在这里。[Worker 说明](../../workers/README.md) · [部署说明](../../deploy/README.md)

安装与启动见[项目 README](../../README.md)。设计和历史验收见[版本计划](../plan/README.md)。
