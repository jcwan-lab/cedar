# Runner、任务与执行历史

**代码和迁移已完成，本机开发与测试库已同步至 `d103_oauth`，其他共享/远程环境仍待同步。** 升级前先读[迁移与回退](#迁移与回退)，不要让旧版 Worker 和新版表结构混用。

Runner 是可复用的工作流方案。任务选定一个 RunnerVersion 和一组冻结输入，执行一次就产生一个 Attempt。比如评估模型 A 与模型 B 会创建两个任务。模型 A 首轮缺少预测，修复后重跑，仍沿用任务 A 的 ID，新增第 2 次执行。

## DB 模型

```text
Runner → RunnerVersion → WorkflowTask
                            ├── WorkflowAttempt #1
                            ├── WorkflowAttempt #2  ← latest_attempt_id
                            └── EvaluationTask      仅评估任务，共用任务 ID
                                  ├── DatasetVersion
                                  └── ModelVersion

EvaluationMetric / EvaluationPrediction → 评估任务及其指定执行
```

| 表 | 责任和约束 |
| --- | --- |
| [workflow_tasks](../../apps/api/db/models/runner.py) | 保存类型、工作区、Runner 版本、申请人、状态、输入、请求快照和最新执行 ID |
| [workflow_attempts](../../apps/api/db/models/runner.py) | 通过 `task_id` 归属任务。工作区与任务一致，执行序号在任务内唯一 |
| [evaluation_tasks](../../apps/api/db/models/evaluation.py) | 一对一扩展评估输入。数据库约束禁止将扩展挂到通用任务上 |
| evaluation_metrics、evaluation_predictions | 通过 `run_id` 关联评估扩展，联合外键约束 `attempt_id` 必须属于同一任务 |

[WorkflowTaskType](../../apps/api/enums/runner.py) 持久化在任务层。SQLAlchemy 使用联表继承，查询 WorkflowTask 可读取两种类型，查询 EvaluationTask 只读取评估任务。创建任务时允许先写入最新执行 ID，事务提交时校验执行归属。

- `evaluation` 使用现有评估创建、调度、产物校验、报告与重跑流程。
- `general` 已支持数据库存储，无需数据集版本或模型版本。尚无通用任务创建接口、执行器或 MCP 工具。RunnerVersion 仍沿用当前模板契约。评估调度器跳过通用任务。

## 兼容范围

[任务与重跑](../../apps/api/services/evaluation/runs.py)、[报告](../../apps/api/services/evaluation/reports.py)、[流水线](../../apps/api/services/evaluation/pipeline.py)、[Worker](../../apps/api/services/evaluation/reconcile.py) 和[数据血缘](../../apps/api/services/datasets/lineage.py)共用新模型。

- HTTP 路径、WebSocket 和 CLI 继续使用 `run_id` 和 `attempt_id`。[MCP](mcp.md) 统一使用 `task_id` 和 `attempt_id`，诊断仍接受旧参数 `run_id`。历史 ID、执行顺序、输入快照、Argo 名称、存储键、后台作业和 Outbox 事件不重写。
- Python 旧导入名 `EvaluationRun` 和 `EvaluationAttempt` 分别指向 `EvaluationTask` 和 `WorkflowAttempt`。旧属性 `run_id` 映射到 `task_id`。
- 直接查询旧表的 SQL 需要调整。原 `evaluation_runs` 查询改用 `workflow_tasks JOIN evaluation_tasks USING (id)`，原 `evaluation_attempts.run_id` 改为 `workflow_attempts.task_id`。历史发布文档保留当时的表名。

## 迁移与回退

[迁移 d102_workflow_tasks](../../apps/api/db/migrations/versions/d102_workflow_tasks.py) 从 `d101_dataset_draft_reviews` 升级。原任务表和执行表原地改名，历史任务标为 `evaluation`，复制数据集和模型引用到扩展表后再移除旧列。PostgreSQL 在事务中验证外键，发现不一致时应停止排查，不能丢弃历史记录。

在已备份的隔离副本中演练。先核实目标库，停止旧版 API、MCP、Worker 和 Scheduler 对该库的访问。迁移会锁表，不能让新旧服务混跑。

1. 在仓库根目录运行 `uv run alembic current` 核对当前版本。保留升级前各表行数及按 ID 排序的快照。
2. 运行 `uv run alembic upgrade d102_workflow_tasks`。再运行 `uv run alembic check`，预期无新增迁移差异。
3. 核对任务、执行、指标、预测、后台作业与 Outbox 明细。按旧 ID 请求历史报告和最新报告，核对执行编号、指标和样本。
4. 仅在隔离副本演练 `uv run alembic downgrade d101_dataset_draft_reviews`。存在通用任务或缺少评估配置时，回退会拒绝执行。保留数据并另行评估恢复方案。确认回退后再使用旧版代码。

正式环境迁移与回退均需维护者明确授权。测试套件会清理专用测试库，不得对待核对的副本或已有业务库运行。

## 已有环境同步记录

**本机开发与测试库已完成同步，其他共享/远程环境仍待同步。** 以下记录各环境实际迁移并验证后的状态。

| 目标环境 | 迁移版本 | 验证时间 | 验证人 |
| --- | --- | --- | --- |
| 本机开发库（`cedar`） | `d103_oauth`（含 `d102_workflow_tasks`） | 2026-12-21 | 本地开发验证（`alembic check` 无差异，4 任务/5 执行/5 指标/9 预测逐字段一致） |
| 本机测试库（`cedar_test`） | `d103_oauth`（含 `d102_workflow_tasks`） | 2026-12-21 | 本地开发验证（`alembic check` 无差异，OAuth 与评估测试 59 通过） |
