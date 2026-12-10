# CEDAR 1.0.0 架构设计

当工程师打开一份评估报告时，应该能查出三个答案：测的是哪个模型？用了哪一版测试集？每条参考答案来自哪次审核通过的标注？本版围绕这条追溯路径设计。训练由工程师在自己的工具链中完成。

## 一条语音样本怎样变成评估依据？

1. **建模板。** 模板作者把 Audio 和 Transcript 控件加入表单，发布 Speech Transcription v1。项目引用该版本，新批次依次经过 Annotate 和 Review。
2. **标注与审核。** 样本 s17 的第一份转写 a1 有错字。标注员按退回意见改好，a2 通过审核。两个修订都保留，可追查当时的决定。
3. **归入数据集。** “回归”指数据负责人将 a2 归入同模板的数据集。发布训练和测试版本时，两组样本互不重叠，每个成员绑定样本 ID 与修订 ID，后续修改不会改变历史版本。
4. **使用数据。** 导出训练集时登记方案名、变换、格式和产物摘要。发起评估时选择测试集、模型和 Runner 的版本，填写业务输入。之后可查看指标、逐样本预测、失败原因和历史对比。

## 哪个组件负责什么？

~~~text
Web UI ── HTTP/OpenAPI ── API（领域服务）──── PostgreSQL
                           │                   └─ 事务事件、版本成员、领取租约
                           └─ 签名上传/下载 ─── S3-compatible storage

PostgreSQL outbox → 投递器 → RabbitMQ → Taskiq Worker
                                         ├─ 回归快照、导出、结果校验
                                         └─ Kubernetes API → Argo Workflow → 对象存储
~~~

Annotation 和 Dataset 在同一后端进程内调用[公共草稿函数服务](draft-service.md)，分别负责各自的授权与提交。

首版将领域逻辑放在模块化单体中，API 与独立 Worker 共用领域包、应用服务和数据库迁移。耗时的评估交给 Argo。

浏览器向 API 申请有时限的文件访问。模型容器只向本次运行的对象存储前缀写产物，由平台校验归档，无需写业务数据库。本地标注与数据集开发可用 Compose；验证评估执行时再用 kind 或 k3d 建开发集群并安装 Argo。

## 为什么选这些技术？

- **API 和持久化**：Python、FastAPI、Pydantic 描述接口。SQLAlchemy、Alembic 与 PostgreSQL 负责数据和迁移。领取、审核、发布都需要事务；外键和唯一约束保护关联，JSONB 保存动态表单和图修订。
- **模板与编辑器**：React、TypeScript 构建交互，JSON Schema 2020-12 与 Ajv 校验数据。表单布局独立于值校验。Dialogue 采用 React Flow 画布、Worker 内的 elkjs 布局和独立的节点编辑面板。[编辑器选型与性能验收](dialogue-editor.md)
- **请求与语言**：用 OpenAPI 生成 TypeScript 类型，TanStack Query 管理请求。通过 i18next 和 Intl 按当前语言显示告警、日期和指标，业务事件保留稳定代码。
- **后台作业**：PostgreSQL 保存作业状态和待投递事件。建议用 RabbitMQ 投递，由 Taskiq Worker 处理，Taskiq Scheduler 定期触发对账。[后台作业选型与恢复流程](../../decisions/0001-background-jobs.md)
- **评估执行**：Argo Workflows 在 Kubernetes 上运行 Runner 定义的 DAG。数据、预测和报告写入 S3 兼容存储，按摘要追踪。
- **验证**：pytest 配合真实 PostgreSQL 检查事务竞争，Vitest 验证组件，Playwright 验证双语端到端流程，开发集群验证原生模板引用和产物回收。

具体依赖版本由首次实施时的兼容测试和锁文件确定。代码按 `apps/api`（含 `workers/`）、`apps/web`、`apps/cli`、`packages/contracts`、`deploy`、`tests` 和 `harness` 组织。

## 谁负责哪些业务记录？

账号、工作区模块开关和目录成员关系见[平台账号与访问控制](access.md)。下表列出模块的业务职责。

| 模块 | 负责的事实 | 写入者 |
| --- | --- | --- |
| Accounts | 平台用户 ID、登录凭据和会话 | 用户、平台管理员 |
| Workspaces | 工作区成员、人员组和组员名单 | 工作区管理员 |
| Templates | 模板、发布版本、输入输出 schema、布局、内置模式 | 模板维护者 |
| Projects | 项目角色与人员组的绑定、批次、步骤、预留、领取与审核记录 | 项目管理员、被授权的标注员与审核员 |
| Datasets | 回归来源、修订、集合成员、训练与测试版本 | 数据负责人 |
| Exports | 已用的训练方案、格式、导出清单和状态 | 已开启导出与数据集模块、且能访问源目录的工程师 |
| Evaluations | 模型版本、Runner 版本、运行、指标和告警 | Runner 管理员注册模板，工程师发起运行，worker 同步结果 |

项目成员可兼任角色，审核按步骤约束避免自审。跨模块通过稳定 ID 和契约连接。即使首版先打通单工作区，也要在表、请求、列表、下载和异步事件上校验工作区归属。

接口需保证三条边界：评估只接受已发布的测试版本；训练用途只记录和导出；图关系以显式边为准。

## 首版范围与待定项

首版建议采用线性步骤，每步一份有效提交，每个批次冻结步骤和模板版本。多人盲标和仲裁可扩展为独立提交槽，留待后续版本。工作台布局仍待选择。[三款布局](ui-options.html) · [实施顺序与验收](delivery.md)
