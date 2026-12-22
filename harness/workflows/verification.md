# 改完后，怎样验证？

从仓库根目录执行。先检查改动涉及的那一层，再沿受影响的调用方验证。依赖安装见[项目 README](../../README.md)。

| 改了哪里 | 先运行 |
| --- | --- |
| Agent 入口、规则、版本索引 | `uv run pytest tests/test_agent_links.py` |
| API | [隔离 PostgreSQL 测试](../../dev/README.md#测试与构建) `./dev/test.sh` |
| Web | `npm --prefix apps/web run build` |
| CLI | `uv run python -m apps.cli --help` |

## 还要实际走哪条路径？

- **文档**：从根入口找一次目标内容。接手者应该知道下一步要做什么，以及如何判断成功。
- **API、Web、CLI**：接口变更验证成功与错误输入，并检查消费者。交互变更实际操作页面。CLI 连接本机 API 后核对受影响命令的输出与退出码。
- **跨服务**：按[版本验收条件](../plan/README.md)选场景。持久化与并发用真实本地 PostgreSQL 验证，Argo 执行用开发集群验证。

交付时列出命令、结果和未验证项。命中[人工检查点](../boundaries/README.md)时，附上等级、范围、证据与确认状态。RZ-2 合并前审查，RZ-3 需按范围事前授权。
