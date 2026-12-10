# 标注任务状态与领取协议

## 从产品经验得到的取舍

CVAT 在 job 上分别暴露负责人、阶段和状态，方便按人或进度筛选。这里沿用负责人和状态分开呈现的做法，把标注、审核都作为可排序的 Step。[CVAT Jobs](https://docs.cvat.ai/docs/workspace/tasks-page/)

Label Studio Enterprise 同时支持自动队列和手动指派，并区分跳过、保留与正式提交。这里选择“默认自领下一条，管理员可定向分配”。Argilla 将暂存草稿和提交作为两个不同的操作，这也适合把内容保存与领取权分开处理。[Label Studio Enterprise 任务分配](https://support.humansignal.com/hc/en-us/articles/39834834684301-How-to-Configure-Task-Assignment-Settings-for-Optimal-Workflow) · [Argilla 标注操作](https://docs.argilla.io/latest/how_to_guides/annotate/)

## 层级和事实来源

Project 定义有序步骤蓝本和成员角色；Batch 冻结步骤配置、标注模板版本和样本集合。BatchStep 实例只有顺序、kind=annotate/review、可领取角色、是否允许自审等配置。每条样本建立一个 WorkItem；它在各步骤的每一轮执行为 StepAttempt，携带 step_id、round、actor、draft_ref、input_revision_id、submitted_revision_id、开始结束时间。首版步骤线性，第一步为 annotate，后续 review 可选。回退目标必须是本批次更早的步骤。

WorkItem.lifecycle 只有 active、completed、cancelled。活动项指向唯一当前 StepAttempt。到达步骤时才创建 attempt，后续步骤用“尚未到达”的视图表示。系统无 stage 层和 pending 状态。UI 可以把 review + ready 显示成“待领取审核”，把 annotate + ready + 退回事件显示成“需返工”。查询按状态、step 和原因分别过滤。

## StepAttempt 状态表

| 从 | 触发与操作者 | 到 | 同事务内的结果 |
| --- | --- | --- | --- |
| 新进入步骤 | 系统创建 | ready | 记录输入修订、轮次与允许领用的人群 |
| ready | 符合权限者自领/指定人开始 | in_progress | 写唯一活动租约、actor、到期时间与递增代次 |
| in_progress | 持有者保存草稿或续租 | in_progress | 保存版本化草稿或延长租约，校验租约代次 |
| in_progress | 持有者释放或租约过期 | ready | 关闭租约、撤销旧代次，保留草稿及作者 |
| in_progress | 标注员提交 / 审核员通过 | completed | 冻结本步结果，创建下一步 ready；末步则关闭 WorkItem，写 AcceptedItem |
| in_progress | 审核员退回并指定较早步骤 | returned | 原审核尝试终结，保存原因，新建目标步骤下一轮 ready，冻结被退回的输入 |
| ready / in_progress | 管理员取消样本 | cancelled | 撤销活动租约，取消 WorkItem 并审计原因 |

completed 的语义只限本次步骤完成；上一步提交以后，样本还可处于 active。审核通过引用被审核的修订，最终 AcceptedItem 指向实际标注修订。退回后重新提交会沿后续步骤重新审核。提交、退回和取消均为显式命令；普通修改 API 不能任意写状态枚举。终结的 attempt 禁止原地改写。

**举例。** 样本 17 的 annotate#1 完成 → review#1 领取后退回（原因“少了一个分支”）→ annotate#2 可领取 → 修订后进入 review#2 → 通过后样本 completed。两次审核、两份标注修订和退回意见都可查。“我的待办”可以列出任务、步骤、负责人、轮次与退回原因。

## 领取与并发

- POST /batches/{id}/claims/next 接收 step_id、幂等键。首版每人每批次每步骤同时持有一条任务，重复点击优先返回其活动租约。管理员 assign(user) 给 ready 任务设置 designated_user_id，限制可领人但不启动计时，受指派者点开始才创建租约。管理员改派已领取任务时显式撤租并审计。
- 同事务先锁定工作区/用户/批次/步骤的领取槽，回收该用户过期占用，再按权限、指定人、技能或角色、回避自审、跳过冷却过滤候选。优先级降序、入队时间和 ID 升序，使用 PostgreSQL FOR UPDATE SKIP LOCKED 选一行并写入租约。活动 attempt、用户槽和幂等键加数据库唯一约束。无候选返回 204。实现与测试要区分“队列已处理完”和“暂时均被占用”。[PostgreSQL 行锁](https://www.postgresql.org/docs/current/sql-select.html)
- 保存、提交、续租须匹配身份、有效租约、generation 和资源版本；以数据库时间判断过期。过期后即使回收器尚未执行也拒写，返回 409 和可恢复提示。晚来的旧页面不得覆盖新持有者的写入。提交重试凭幂等键返回原提交结果。
- 初始建议租期 15 分钟、活动页面每 60 秒续租，按部署可调。关闭标签页自然过期。后台与领取路径用同一回收逻辑，回收和提交串行锁定相同行。草稿独立于租约，交接时展示来源，接手者显式继续或另起草稿。审核员不能通过自己提交的输入修订。
- 跳过是“释放租约 + 本人对此样本的临时冷却 + 记录原因”，其他合格人可继续。遇到损坏数据可上报问题，由管理员撤出并记录原因。队列顺序不作为业务完成证据。
- 状态更新、领域事件、派生下一步与 outbox 共用事务。幂等键绑定操作者及请求摘要；不同 payload 复用同键报冲突。唯一约束保证一个 WorkItem 同时只有一个活动 attempt，每个 attempt 只有一份终结决定。

## 必测场景

两人同时领取一条任务只成功一次；同人两次请求不会占两条；双标签页旧版本保存被拒绝；断线过期草稿仍在；管理员改派后旧租约失效；非指定人不可领；提交重试只创建一个下游 attempt；退回重做不会覆盖上一轮；取消和提交竞争只产生一个终态；无审核项目可在标注末步完成并回归。
