# 业务领域

在 CEDAR 里，“数据回归”指把审核通过的标注归入数据集。阅读需求时，可用下表查项目名词及其设计来源。

| 术语 | 含义 | 设计来源 |
| --- | --- | --- |
| Template / Dialogue | 模板决定数据类型，对话是使用固定编辑器的内置模板 | [模板设计](../plan/release_1.0.0/data.md) · [对话图](../plan/release_1.0.0/dialogue.md) |
| Project / Batch / Step | 描述标注工作在哪个项目、哪一批、哪一步执行 | [当前步骤分配规则](../architecture/step-assignments.md) · [初版步骤与领取](../plan/release_1.0.0/workflow.md) |
| 数据回归 / DatasetVersion | 将通过审核的修订归入数据集，再冻结版本成员 | [归集与数据版本](../plan/release_1.0.0/data.md) |
| Runner / WorkflowTask / Attempt | 方案、任务与单次执行。EvaluationTask 以共享 ID 扩展 WorkflowTask，重跑新增 WorkflowAttempt | [任务类型](../architecture/runner.md) · [评估设计](../plan/release_1.0.0/evaluation.md) |

各项能力的交付状态见[版本计划](../plan/README.md)。
