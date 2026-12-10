# 后台作业采用 Taskiq

**当前进度**：Compose 已接入 Taskiq Worker、Scheduler、RabbitMQ 适配器与 PostgreSQL 作业账本/Outbox。API、Web、CLI 的基础启动仍可独立于消息队列。[服务入口](../../apps/api/workers/README.md)

## 各组件负责什么？

- **PostgreSQL** 记录导出、评估及其业务状态。每次执行的平台动作都登记在[统一作业表](../plan/release_1.0.0/background-jobs.md)。作业记录与待投递事件（outbox）在同一事务写入。即使队列暂时不可用，已经接受的请求也有记录。
- **RabbitMQ + Taskiq** 投递并执行平台任务，例如生成导出文件、提交 Argo 工作流、收集产物。Taskiq Scheduler 可以触发定期对账；各个任务仍须能重复执行。[Taskiq 架构](https://taskiq-python.github.io/guide/architecture-overview.html) · [RabbitMQ 适配器](https://github.com/taskiq-python/taskiq-aio-pika)
- **Argo** 运行用户选择的 Runner，包括模型推理、评分、资源调度和节点重试。提交任务完成后释放 Taskiq Worker，评估结果稍后写回业务库。

## 一次评估如何经得起进程重启？

1. API 提交包含 `EvaluationRun`、评估 attempt、提交作业和 outbox 的数据库事务。独立投递器读取未投递事件，发送携带稳定 `event_id` 和 `attempt_id` 的任务。只有收到 broker 确认并确认路由成功后，才把事件标记为已投递。
2. 若投递器发完消息就退出，重启后可能再发一次。Worker 按 `attempt_id` 使用确定的 Workflow 名称；若 Argo 已创建，则校验归属并关联已有对象。如果已有运行证据但 Workflow 已被清理，进入对账流程，避免重新发起推理。
3. 消费端采用支持确认的持久队列，处理结果落库后确认消息。瞬时错误有限重试，超过上限留下可查的失败原因。Worker 崩溃、连接中断和消息重投均按可能重复处理设计。[Taskiq 确认策略](https://taskiq-python.github.io/guide/cli.html) · [重试中间件](https://taskiq-python.github.io/available-components/middlewares.html)
4. 定期对账检查长期未推进的运行，结合 Argo 状态与产物恢复进度。即使提交任务执行成功，也要等产物契约校验通过后，才将评估标为成功。[评估契约](../plan/release_1.0.0/evaluation.md)

## 取舍与首次验收

RabbitMQ 会增加一个需要部署和观测的服务，换来现成的任务投递、确认和重投能力。自建 PostgreSQL 轮询 Worker 可以少部署一个服务，但需要维护任务消费和重试机制。首版优先复用团队熟悉的 Taskiq。评估、导出进度直接查业务库，首版无需单独部署 Redis 保存 Taskiq 返回值。

接入时在本地用真实数据库和 broker 演练三个中断点：数据库已提交而 broker 不可用、消息已发布而投递标记未写回、Argo 已接受请求而 Worker 尚未记录结果。验收时应能找到原作业，每次 attempt 最多对应一次实际评估。
