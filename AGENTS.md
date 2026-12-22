# CEDAR · Agent 工作指南

按当前问题选一个入口。跨模块改动，先找调用双方，再查契约和验证方法。

## MCP 联调范围

CEDAR MCP 只在本机联调。仅用 stdio 或回环地址，不开放局域网或公网，不建立公网隧道，不配置云端直连。以[本机验收计划](harness/plan/release_1.0.2/remote-mcp.md)为准。

## 写 Markdown 时，先考虑读者

**文档写给接手这项工作的人，需要降低文档的信息密度**

- 开头先回答读者最关心的问题：现在能做什么、该选哪个方案，或在哪一步需要停下来。随后再展开理由和实现细节。
- 用能说明内容的小标题。一段讲清一件事，操作按先后顺序写，命令旁给出预期结果。
- 首次出现的项目术语用一句话解释。状态机、数据契约等复杂概念，先举一个能走通的例子，再列字段与边界情况。
- 表格用于查找和比较。如果每个单元格都需要一段解释，就按主题拆成小节。完整约束留在所属文档，入口只给路径。
- 交付前以接手者的身份读一遍：只看标题能找到问题吗？照着步骤知道做到哪里算成功吗？涉及风险时能找到谁来批准吗？

## 理解需求与设计

- **[版本计划](harness/plan/README.md)**：查下一版计划和已发布版本的迭代范围、领域设计与验收条件；跨会话开发时，也在这里查看或记录已完成项、关键决定和验证证据。**每完成一个用户可见的功能里程碑或阶段验收后，必须同步更新根目录 [README.md](README.md) 与 [README_zh.md](README_zh.md) 中的「Development Progress / 开发进度与当前能力」章节**，确保开源读者看到的进度与实际能力保持一致。
- **[当前版本发布说明](release.md)**：每个 `release/<x.y.z>` 分支都须在根目录维护小写的 `release.md`，注明对应版本、主要变化、升级事项和验证结果，并链接到 [版本归档](releases/README.md) 中的完整说明。打标签前，核对目标提交的 `release.md`、`releases/<x.y.z>.md`、归档索引和中英文 README 与发布版本一致。
- **[业务领域](harness/domains/README.md)**：查 CEDAR 专用术语（如 `Template / Dialogue`、`Project / Batch / Step`、数据回归、`DatasetVersion`、`Runner / EvaluationRun`）的准确含义及对应设计文档。
- **[代码地图](harness/architecture/README.md)**：查 `apps/api`、`apps/mcp`、`apps/web`、`apps/cli` 与 `packages/contracts` 的源码入口、应用目录结构、分层依赖方向和调用关系。
- **[接口与交换格式](harness/contracts/README.md)**：改字段或数据格式前，查 HTTP API（`/openapi.json`）、对话图往返格式、评估工作流产物的定义位置，以及读写双方路径。
- **[架构决策](harness/decisions/README.md)**：查跨版本技术选型（ADR，如后台作业采用 Taskiq）的背景、备选方案、取舍理由与代价；需要替代既有方案时在这里新增记录。

## 实现与验证

- **[工程约定](harness/rules/engineering.md)**：写代码与评审的统一规范，涵盖 Python/TS 枚举与严格类型边界（`CedarInputSchema` / `CedarSchema`）、`routers → services → db` 单向分层、跨模块改动要求与产品语言规范。
- **[RZ 分级](harness/boundaries/README.md)**：动手前评估改动风险等级（RZ-0 至 RZ-3）与对应人工检查点，明确哪些变更需要维护者评审（RZ-2）或事前方案与执行授权（RZ-3）。
- **[开发脚本](dev/README.md)**：本地源码开发入口，后端回归优先使用 `./dev/test.sh` 创建和清理隔离 PostgreSQL 实例。另见首次依赖准备、用 `./dev/start.sh` 启动 API/Web 热重载，以及加 `--with-jobs` 联调 RabbitMQ Worker 与 Scheduler。
- **[验证指南](harness/workflows/verification.md)**：按改动层（文档路由、API、Web、CLI、跨服务）选择本地验证命令与必走联调路径，并说明交付时需附带的验证证据。
- **[项目技能](.agents/skills/README.md)**：查找仓库内可复用的多步操作技能（`<技能名>/SKILL.md` 及其配套脚本与示例）。
- **[自动检查](harness/hooks/README.md)**：确认哪些检查由 CI 或工具自动触发（如定期运行的文档路由与健康接口巡检工作流），以及如何本地复跑和登记新的 Hook。

## 排障与维护

- **[运行手册](harness/runbooks/README.md)**：按故障现象定位问题（如 Web 显示 API 无法连接时，用 `apps.cli health` 与 Vite 代理配置逐段排查并记录结果）。
- **[质量巡检](harness/quality/README.md)**：审查代码或文档漂移、执行巡检规程、跟进技术债记录与核对黄金原则，并查看当前自动化测试证据。
- **[Agent 行为评测](harness/evals/README.md)**：调整路由、规则或技能后，用标准复跑样例验证 Coding Agent 是否找对资料、基于源码作答且按指令行动（区别于平台自身的模型评估）。

新增一级目录时，在这里补一条“什么时候读”的路由。
