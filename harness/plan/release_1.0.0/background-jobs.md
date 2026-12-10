# 去哪里查一次后台作业？

首版设计使用一张 PostgreSQL 表 `background_job` 统一记录 Taskiq 作业。每行代表一个有明确完成条件的动作。例如一次评估会有“提交 Workflow”和“收集结果”两个作业。前者成功后，用户看到的评估仍可以是运行中。

## 每行保存什么？

| 用途 | 字段和约束 |
| --- | --- |
| 找到作业 | `job_id` 主键，`scope_key` 为工作区或系统作用域，`task_name` 为注册任务名 |
| 对应业务 | `subject_type`、`subject_id` 指向导出记录或评估 attempt 等对象。工作区用户只能查看本工作区的记录 |
| 防止重复创建 | 唯一键为 `(scope_key, task_name, idempotency_key)`。评估提交使用 attempt ID，定时对账使用调度时间窗口 |
| 跟踪执行 | `status`、`attempt_count`、`next_retry_at`、`lease_until`。最近一次 Taskiq 消息 ID 用于关联日志 |
| 排查问题 | 创建、首次开始、最后更新和结束时间，最近错误码与脱敏摘要。大文件和业务输入通过业务记录引用 |

按业务对象建索引，方便从评估或导出详情查看作业。对账按状态和到期时间查找应重试或租约已过期的作业。

## 以提交评估为例

1. API 在同一个事务里创建评估 attempt、状态为 `awaiting_dispatch` 的作业和引用 `job_id` 的 outbox 事件。相同幂等键的重复请求返回原记录。
2. 投递器收到 broker 确认后标记 outbox 已投递，并尝试把作业推进到 `queued`。Worker 可能更早收到消息，因此可从上述两种状态原子领取，转为 `running`。迟到的确认不能覆盖运行中或终态。
3. Worker 领取时递增 `attempt_count` 并获得租约。它使用稳定的评估 attempt ID 提交或找回同一 Workflow。保存关联后，将该作业设为 `succeeded`。后续采集作业校验产物后才更新评估结果。
4. 可重试错误转为 `retry_wait`，在同一事务创建下一次到期投递事件。耗尽次数转为 `failed`。租约过期先对账，再决定补记成功或重试。完成写入须匹配当前领取序号，防止旧 Worker 覆盖新结果。

同一作业的消息重投沿用原 `job_id`。显式重新评估会创建新的业务 attempt 和作业。接入时至少验证重复请求、重复消费、Worker 崩溃，以及“提交作业成功但 Argo 评估失败”四种情况。
