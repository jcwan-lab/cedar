# CEDAR 1.0.0 开发计划

**这是开发计划。** 当前骨架提供 API 健康检查、双语 Web 入口和 CLI。下列文档描述 M1 至 M6 的目标，达成条件见[交付与验收](delivery.md)。

## 按问题选读

| 开发资料 | 阅读目的 |
| --- | --- |
| [架构与技术选型](architecture.md) | 系统边界、部署拓扑、模块职责 |
| [平台账号与访问控制](access.md) | 登录、工作区模块和数据集目录授权 |
| [模板、数据回归与版本](data.md) | 模板 ID、训练导出、冻结的测试版本 |
| [数据集版本哈希](version-hash.md) | 比较两次发布的样本和成员清单 |
| [Taskiq 统一作业表](background-jobs.md) | 查询平台后台动作、重试与业务结果 |
| [项目步骤与任务领取](workflow.md) | 并发、租约、返工、审核 |
| [标注交换与预标注回显](annotation-exchange.md) | 对话 JSONL、文件上传、字段映射与编辑器回显 |
| [Dialogue 图契约](dialogue.md)及[往返金样](fixtures/dialogue-branches.json) | 保留节点、左右端口、顺序与横向边 |
| [Dialogue 标注存储](dialogue-storage.md) | 从项目提交、审核和数据集冻结追到两种导出 |
| [Runner 与评估](evaluation.md) | 原生 Argo 模板与结果溯源 |
| [界面与国际化](interface.md)及[三种布局](ui-options.html) | 布局待选，系统文案与用户内容分开 |
| [交付与验收](delivery.md) · [阶段清单](roadmap.md) | M1 至 M6 的实施顺序、阶段开发清单与验收打勾表 |

## 还需决定什么？

工作台布局仍待选定，领域契约可以先实现。如果引入跨模板转换、平台内训练调度、非线性审核或不兼容的交换格式变更，先在对应设计中记录范围变化和决定。
