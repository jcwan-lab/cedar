# CEDAR 1.0.3 · Navigator V1

**尚未发布。** `release/1.0.3` 提供默认关闭的 Web 对话导航。当前可安装版本见 [1.0.2 发布记录](releases/1.0.2.md)。

**[候选版验收](harness/plan/release_1.0.3/rc-acceptance.md)** 已冻结 102 个工具和 105 项 Web 动作的支持范围。数据集、项目、任务、导出等列表显示可复制的自增编号，如“项目 #12”。每张表独立编号，原有 UUID 和链接保持有效。标准 API 支持按条确认外发，默认关闭。Gemini 真实合成全量回归严格通过 6/12、43/50、7/11，补测单列，累计估算 0.073225 美元。本地隔离回归 464 项均已通过（含更新控件清单后复测的 1 项），浏览器与作业时间线复核 7 项通过。当前仅供评审。

本地分支可从工作区右侧打开、上下调整面板与输入框。支持按项目查进度、按列表查 Runner 数量和切换快捷操作。本版可搜索 66 项英文指南，按本轮提问语言用中文或英文回答，定位项目、任务、数据集和作业，诊断指定评估执行。模型可在九个模块中查找业务知识，区分概念解释、操作指南和实时查询。追问时可沿用已授权的知识，按用户要求展开或概括。仅能在 Web 执行的操作也可获得分步说明。普通对话通过 SSE 逐段显示 Markdown，支持复制和跳到最新消息。业务数据和操作卡片在最终校验后显示。生成时可查看进度、停止请求并编辑下一条草稿。支持跨页追问、已确认偏好和滚动压缩。单独开启写入后，可预览并确认创建标注项目、数据集和评估任务。新增注册 Runner、模型、新建项目批次和编辑项目或 Runner 的名称与说明。模板校验沿用页面表单，样本不进入对话。新增最近一次项目导出、指定执行的节点日志和清单摘要。另有 37 项受控写入只在本地隔离验收时可用。MCP 仍限本机。[覆盖盘点](harness/plan/release_1.0.3/web-actions.md)仍有未接入项。

标注批次改为[按步骤分配成员和人员组](harness/architecture/step-assignments.md)。旧角色接口已移除。升级前需备份数据库，回退需恢复快照。

本地升级需依次应用 `d104_navigator`、`d105_navigator_usage`、`d106_navigator_topics`、`d107_navigator_actions`、`d108_step_assignments`、`d109_navigator_memory` 和 [d110_display_ids](apps/api/db/migrations/versions/d110_display_ids.py)。d110 会锁表回填历史编号，须先备份并预留维护时间。仅打开 `CEDAR_NAVIGATOR_ENABLED` 时可使用页面快捷操作。自由输入还需模型及外发审核配置。`CEDAR_NAVIGATOR_WRITES_ENABLED` 默认关闭。模型开关默认关闭。

当前页行号和历史结果独立排序。模板、标注与 DAG 画布提供本地检查。报告可查看预测缺失和数值指标，对比绑定原执行。跨项目切换时，晚到的进度回复保留原项目。训练导出区分失败、未就绪和可前往下载。单条消息最多 60 秒。作业抽屉与对话之间切换后可返回原作业。Chrome 已分开核验平台和工作区管理入口。

[对话专项验收](harness/plan/release_1.0.3/navigator-chat-acceptance.md)中，Gemini 3.5 Flash-Lite 在最近一次整组中通过 18/19 个合成场景。草稿与提交的区别单独复测通过。Runner 连续追问可按要求展开或缩短回答。在权限页也可以发现 Runner 查询工具并读取工作区总数。

[此前的隔离 PostgreSQL 离线回归](harness/plan/release_1.0.3/local-acceptance.md) 420 项通过（含两轮模拟与评分器测试），Web 构建和 Chrome 合成场景已通过。另行授权的[第十五轮 Gemini 3.5 Flash-Lite 合成验收](harness/plan/release_1.0.3/gemini-round-15.md)严格通过基础 11/12、业务 50/50、新增回合 11/11。滚动摘要与跨页定位通过，一道评估指南题未通过。已按工具拆分参数，分开校验能力查询与创建请求。合成创建题只验证补参。本机 dev 已验证普通聊天走 Gemini、断线只保留快捷操作。生产环境未开放普通聊天外发，未部署。合并前仍需维护者评审。

[完整发布说明](releases/1.0.3.md) · [版本索引](releases/README.md) · [验收证据和缺项](harness/plan/release_1.0.3/checklist.md#验收记录)
