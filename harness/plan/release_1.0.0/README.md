# CEDAR 1.0.0 开发计划

**当前状态：M0–M6 主体能力与 1.0.0 发布准备已完成（`release/1.0.0` 分支，71 项自动化测试通过，Web 生产构建与 `cedar-cli.pyz` 独立包验证通过）。** 下列文档记录 1.0.0 各领域设计与验收标准，阶段打勾进度与验证证据见[阶段清单](roadmap.md)与[交付与验收](delivery.md)。

## 按问题选读

| 开发资料 | 阅读目的 |
| --- | --- |
| [架构与技术选型](architecture.md) | 系统边界、部署拓扑、模块职责 |
| [平台账号与访问控制](access.md) | 登录、工作区模块、一次性邀请/重置 Token 与数据集目录授权 |
| [模板、数据回归与版本](data.md) | 模板 ID、训练导出、冻结的测试版本 |
| [数据集版本哈希](version-hash.md) | 比较两次发布的样本和成员清单 |
| [Taskiq 统一作业表](background-jobs.md) | 查询平台后台动作、实时 Timeline、重试与业务结果 |
| [项目步骤与任务领取](workflow.md) | 并发、租约、返工、三阶段审核与验收 |
| [标注交换与预标注回显](annotation-exchange.md) | 对话 JSONL、文件上传、字段映射与编辑器回显 |
| [Dialogue 图契约](dialogue.md)及[往返金样](fixtures/dialogue-branches.json) | 保留节点、左右端口、顺序与横向边 |
| [Dialogue 标注存储](dialogue-storage.md) | 从项目提交、审核和数据集冻结追到两种导出 |
| [Runner 与评估](evaluation.md) | 原生 Argo 模板、实时 DAG、对比与结果溯源 |
| [界面与国际化](interface.md)及[三种布局](ui-options.html) | 双语工作台与系统文案分离规范 |
| [交付与验收](delivery.md) · [阶段清单](roadmap.md) | M1 至 M6 的实施顺序、阶段开发清单与验收打勾表 |

## 范围演进约定

如果引入跨模板转换、平台内训练调度、非线性审核或不兼容的交换格式变更，需先在对应设计文档与 ADR 中记录范围变化与决定。
