# 一个字段改了，哪些地方要跟着验？

先找到格式的定义，再沿读写双方各走一遍。已有格式变更时，要覆盖旧数据、新数据和实际调用方。

- **HTTP API**：Pydantic 模型定义响应。启动服务后，从 `/openapi.json` 查看实际接口，再检查两个客户端怎样读取它。[API 路由](../../apps/api/main.py) · [Web](../../apps/web/src/main.tsx) · [CLI](../../apps/cli/__main__.py)
- **对话图交换**：设计说明编辑器、数据库和导出文件怎样传递同一张图。核对具体字段时，打开带左右分支的样例。[图契约](../plan/release_1.0.0/dialogue.md) · [往返样例](../plan/release_1.0.0/fixtures/dialogue-branches.json)
- **工作流产物**：评估工作流写预测和指标，平台收集并验证这些文件。[Runner 设计](../plan/release_1.0.0/evaluation.md)

可执行的共享 schema 归入[共享契约目录](../../packages/contracts/README.md)。
