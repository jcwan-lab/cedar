<p align="center">
  <img src="assets/cedar-logo.svg" width="120" alt="CEDAR Logo" />
</p>

<h1 align="center">CEDAR</h1>

<p align="center">
  <strong>C</strong>uration and <strong>E</strong>valuation of <strong>D</strong>atasets with <strong>A</strong>nnotation <strong>R</strong>evisions
</p>

<p align="center">
  <a href="README.md">English</a> | 简体中文
</p>

---

**CEDAR** 是一个面向 AI 数据标注、数据治理与模型评估的开源数据中心。团队可以用低代码模板组织标注和审核，将验收通过的样本发布为可追溯的数据集版本，再通过 **Argo Workflows** 运行模型评估。从评估结果可以查回当时使用的数据和标注修订。

| 字母 | 含义 | 对应的平台能力 |
| --- | --- | --- |
| **C** | **Curation · 数据整理** | 导入样本、映射字段和预标注，把合格数据归入目标数据集 |
| **E** | **Evaluation · 模型评估** | 用冻结的测试集运行模型，记录预测、指标和逐条结果 |
| **D** | **Datasets · 数据集** | 管理训练集、测试集及其版本，保存每次发布的成员清单 |
| **A** | **Annotation · 标注** | 用低代码模板定义标什么、怎样呈现，再按项目分派标注和审核 |
| **R** | **Revisions · 修订** | 保留每次提交及其来源，让一条评估结果能追到当时采用的标注 |

> **最新发布**　[CEDAR v1.0.3](release.md) · [升级说明](releases/1.0.3.md) · [本地源码开发](dev/README.md)
>
> **使用提示**　CEDAR 尚未在商业项目或大规模生产环境中验证，请在采用前评估其适用性。

---

## 📊 开发进度与当前能力

**CEDAR v1.0.3** 支持给批次中的标注、审核和验收步骤分别分配成员或人员组。「我的任务」只显示本人参与的步骤。旧项目角色接口已移除，升级前请备份数据库，核对[步骤分配变化](harness/architecture/step-assignments.md)和[迁移说明](releases/1.0.3.md)。

- **按编号传阅记录**。项目、数据集、任务和导出等列表显示固定的数字 ID。每张表独立编号，分享时请带上类型，例如「数据集 2」。原来的 UUID 链接和 API 引用继续有效。
- **导出与下载**。选择数据集冻结版本后，点击「快速下载」即可下载最近就绪的 ZIP，尚无文件时可配置新导出。也可以在 Navigator 对话中选版本、项目或批次，复用已有文件或确认新建导出，完成后直接下载。评估报告、指标和预测结果按选定的执行下载。

### Navigator V1 实验功能

当前源码默认启用 [Navigator](harness/plan/release_1.0.3/README.md)。从工作区右侧或按 Ctrl/⌘ K 打开，快捷操作随页面和权限变化。设置 `CEDAR_NAVIGATOR_ENABLED=false` 可关闭入口。已发布的 `v1.0.3` 标签仍需显式设置为 `true`。

标准部署默认关闭模型调用和助手写入。未连接模型时仍可使用页面快捷操作。[本机开发](dev/README.md#本机使用-navigator)使用本地数据库并配置 `GEMINI_API_KEY` 后可体验自然语言对话。[合成题验收](harness/plan/release_1.0.3/rc-acceptance.md)显示指南选择、跨页指代和连续摘要仍可能出错，请在确认前核对操作对象。

### 本地 Agent 如何使用 CEDAR

CEDAR 通过模型上下文协议（MCP）向同一台电脑上的用户自选 Agent 提供六个只读工具。模型选择、对话和工具调用由本地 Agent 负责。

用户可通过 MCP 查询有权访问的数据，不能修改数据或重跑任务。服务不支持远程连接。[启动服务并连接本地 Agent（以 Codex CLI 为例）](apps/mcp/local-agent.md)

| 可以请 Agent 做什么 | MCP 工具 |
| --- | --- |
| 列出我能访问的工作区 | `list_workspaces` |
| 查找评估任务及其最近一次执行 | `list_workflow_tasks` |
| 检查最新或指定历史执行是否缺少预测结果 | `inspect_attempt` |
| 汇总评估指标和预测覆盖率 | `summarize_report` |
| 追溯冻结数据集版本的父版本与来源修订 | `trace_version` |
| 判断两个任务的最新执行是否可比，查看指标变化 | `compare_runs` |

[MCP 服务](apps/mcp/README.md)支持 stdio 和本机 Streamable HTTP。HTTP 入口 `/mcp` 默认关闭，工具默认仅启用 `inspect_attempt`。使用[内置 OAuth](harness/architecture/oauth.md)可配置全部六个工具。用户通过 CEDAR 登录确认授权，可随时在「已授权应用」撤销。每次访问仍受本人业务权限限制。

### 版本变化

[工作流任务与执行记录](harness/architecture/runner.md)已拆分，保留原评估 ID、历史结果和 REST 接口。通用任务目前仅支持存储。升级本机开发库需依次完成 `d102_workflow_tasks` 和 `d103_oauth` 迁移，使用授权页前还需构建 Web。

在 CEDAR 1.0.1 中，修改过的参考答案须由另一名具备资格的验收人通过，才能进入新数据集版本。冻结样本、导出和评估输入都读取该版本验收的答案。此版本还支持标注自动暂存与重试、样本分页浏览、按原模板查看历史样本，以及逐样本评估对比。[1.0.1 发布说明](releases/1.0.1.md)

### ✅ 当前已可用能力（已完成端到端验证）

| 模块 | 现在可以直接做什么 | 支持端 |
| --- | --- | --- |
| **账号权限与多工作区** | 初始化平台管理员、创建/切换工作区、管理工作区成员与模块级权限开关；Web Cookie+CSRF 与 CLI Bearer 双认证，停用/改密即时撤销全量会话。 | Web · API · CLI |
| **低代码拖拽模板设计器** | 拖拽式模板画布（单/多音频、文本、单选/多选、数值、布尔、图片及内置 **Dialogue 对话图**），支持同路径样本校验预览与不可变版本发布（`v1`、`v2`…）。 | Web · API · CLI |
| **三阶段标注协作（My Tasks & Projects）** | 按项目聚合展开的 **My Tasks** 队列与每步骤实时进度条，完整支持 **标注 → 审核 → 验收** 三阶段流转；并发领取锁（`SKIP LOCKED`）、打回返工修订链、服务端版本化草稿自动续接、工作台内联音频播放、活跃工时统计与批次验收结果直接导出。 | Web · API · CLI |
| **Dialogue 对话图编辑器** | 多轮分支与工具调用可视化画布，支持无损导出与再导入（`cedar-exchange-v1` 完整包 + 标准 OpenAI JSONL）。 | Web · API · CLI |
| **数据集、冻结版本与全链路血缘** | 目录树继承授权与兄弟目录隔离；CSV/JSONL 预标注映射导入（支持分隔符拆分多音频并绑定本地 S3）；同模板数据回归、3 层 SHA-256 内容寻址哈希、`train / test` 冻结版本（`v1 → v2` 派生与拆分互斥校验）；**跨模块数据血缘弹窗**；以及支持反映射的 CSV/JSONL 训练集导出与签名下载。 | Web · API · CLI |
| **Argo Runner、模型库与模型评估** | 全屏可视化 **Argo DAG 编排画布**（支持任意多分支分流 Fan-out 与汇合 Fan-in、自动防成环、`@sha256` 镜像固定与运行时参数表单）；可复现模型版本库；绑定冻结测试集版本（如 `v1`）发起评估、WebSocket 实时查看 Argo DAG、逐条样本 WER/指标下钻及中英文评测报告导出。 | Web · API · CLI |
| **异步作业与统一时间线** | PostgreSQL Outbox + Taskiq Worker/Scheduler、全站实时异步任务 Timeline（`/jobs/ws` 与成功/错误提醒）、项目与数据集异步 ZIP（可选媒体附件）导出，以及一键演示数据技能 [`seed-demo-data`](.agents/skills/seed-demo-data/SKILL.md)。 | API · Worker · Web · CLI |

[v1.0.2 发布说明与升级步骤](releases/1.0.2.md) · [双库隔离测试](tests/test_mcp_database_isolation.py)

---

## ✨ 核心特性

### 1. 丰富的标注方式与低代码模板构建
CEDAR 用一套可扩展的工作台覆盖多种 AI 数据标注形态，业务团队无需为每个新任务定制开发前端页面。通过 **低代码可视化模板设计器**，模板作者可以拖拽组合输入组件（单/多音频、文本、图片、结构化 JSON）与标注控件（文本框、单选/多选、数值评分、布尔开关、时间区间等），配置校验规则与画布布局，在发布前使用真实样例进行实时 UI 组件预览，并支持不可变版本发布（`v1`、`v2`…）与 Schema 破坏性变更检测：

- **语音转写与音频质检（ASR）**：内置内联音频播放器（支持单轨与多音频拆分）、转写输入框、说话人/质检标签、活跃工时统计、自动续期领取租约与服务端草稿自动恢复。
- **多轮分支与工具调用对话树（LLM / Agent）**：内置 **基于树节点的 Dialogue 对话图画布**，支持可视化编排多轮对话、并行多分支回复、System Prompt、LLM 工具调用（`tool_calls`）、节点级 Loss 开关与分支排序，并支持无损导出与再导入（`cedar-exchange-v1` 完整包与标准 OpenAI JSONL）。
- **文本分类、指令微调（SFT）与偏好打分**：自由组合上下文、提示词、单/多选分类标签、质量分与安全合规标记，快速搭建 LLM SFT / RLHF 与通用 NLP 标注任务。
- **多模态扩展与全链路契约对齐**：所有低代码模板版本天然与数据集目录（Folder）、冻结版本及评估 Runner 绑定，确保标注产出与模型评测输入零摩擦衔接。

#### Dialogue 多轮分支对话树标注画布
*可视化编排多轮分支、工具调用（Tool Calls）与节点属性面板，内置缩略图导航与分支排序，草稿保存受行锁与乐观锁（CAS）并发保护。*

<p align="center">
  <img src="assets/screenshot-dialogue-canvas-zh.png" width="100%" alt="CEDAR Dialogue 多轮分支对话树标注画布" />
</p>

#### ASR 语音转写标注工作台
*支持内联音频试听、自动续期租约、活跃工时计时、草稿暂存与一键提交下一条。*

<p align="center">
  <img src="assets/screenshot-asr-annotation-zh.png" width="100%" alt="CEDAR ASR 语音转写标注工作台" />
</p>

👉 详见[模板与数据契约](harness/plan/release_1.0.0/data.md) · [标注交换与预标注回显](harness/plan/release_1.0.0/annotation-exchange.md)。

### 2. 从标注项目形成可复用的数据集
项目按批次组织样本，每个批次固定模板版本和标注、审核步骤。审核通过后，数据负责人可以把指定修订归入同模板的数据集（**数据回归**）。发布版本时冻结样本清单和对应修订——即使后来改了某条转写，之前发布的测试集仍能读到当时的参考答案。
- **训练集**：尊重算法工程师个人训练模型的工作流，平台只记录使用的数据版本、字段映射、导出格式和登记的训练方案。
- **测试集**：交给评估流程。报告关联测试集、模型和评估方案的具体版本，可从汇总指标下钻到某条样本，核对输入、参考答案与预测。

👉 详见[数据集版本设计](harness/plan/release_1.0.0/version-hash.md)。

### 3. 用 Argo 适配基于数据集的模型评估
CEDAR 使用 **Runner** 封装一份可复用、有版本的评估方案。维护者用 Argo 的 `WorkflowTemplate` 编排数据准备、模型推理和评分步骤，声明镜像、CPU/GPU 资源、步骤依赖和输出格式。运行评估的人只需选择兼容的测试集版本、模型版本和 Runner，再填写方案需要的参数即可。

👉 详见[Runner 与评估设计](harness/plan/release_1.0.0/evaluation.md)。

### 4. 面向本地 Agent 的 CLI：用阅读与编排能力管理海量数据
除了传统的 Web 工作台和 HTTP API，CEDAR 还提供零依赖的跨平台 **CLI**（标准输出返回结构化 JSON，错误走 `stderr` 与非 0 退出码），天然适合与用户本地的 **Agent** 结合，承担大量**非标注类**的数据管理工作：
- **释放 Agent 的阅读与归纳能力**：直接通过 CLI 读取样本、修订记录、数据集清单与评估结果，让本地 Agent 快速完成海量数据的抽检、分类归纳、异常排查与摘要分析。
- **高效批量管理，减少网页手工点选**：把批量检索筛选、版本核对、数据归集、导出清洗与评估触发等重复操作交给 Agent 串联执行，人只需专注在 Web 端做精细标注与审核。

👉 详见[CLI 使用说明](apps/cli/README.md)。

### 5. CEDAR Navigator 在当前对话中完成操作

连接模型后，可以用自然语言查询当前项目进度、排查评估问题，或直接在对话里下载数据。以下载数据集为例，用列表中的实际编号替换下方的 1。

> 帮我下载数据集 1。

1. **核对数据集**。Navigator 在当前会话展开「数据集导出」卡片，显示你有权访问的数据集。核对编号和名称，选择冻结版本。
2. **选择下载方式**。已有合适的文件时，直接点击「下载」。需要新文件时，选择格式和是否包含附件，再点「预览导出」。
3. **点击开始**。核对范围后点击「确认导出并下载」，此时才会创建导出任务。卡片跟踪进度，文件就绪后由浏览器下载 ZIP，无需跳转到导出页面。

<p align="center">
  <img src="assets/screenshot-navigator-export-zh.png" width="400" alt="Navigator 在对话中预览数据集 1 的冻结版本 v2，确认后导出并下载 CSV 和附件" />
</p>

标注项目也可以在对话中按批次和标注状态导出。下载沿用本人在 Web 的权限。没有连接模型时，可在数据集或项目页点击 Navigator 的「导出与下载」打开同一张卡片。

---

## 🚀 快速开始

### 本地源码开发
在一个终端运行以下命令启动 API 和 Web，保存源码后自动重载：
```bash
./dev/start.sh
```
需要后台任务时，使用 `--with-jobs` 一起启动 Worker 和 Scheduler：
```bash
./dev/start.sh --with-jobs
```
运行 `./dev/test.sh` 可在独立的本机临时 PostgreSQL 实例中执行后端测试。完整环境准备与联调说明见[首次安装与本地联调](dev/README.md)。

### 一键初始化全模块演示数据（项目内置 Skill）
本地服务启动后，可直接运行内置技能 [`seed-demo-data`](.agents/skills/seed-demo-data/SKILL.md)（或让你的本地 Agent 执行该 Skill），为所有模块初始化可立即浏览与交互的示例数据（含 2 个标注项目：1 个已完结用于数据集版本与血缘溯源、1 个进行中沙盒用于直接试听标注/审核/验收，以及模板、数据集 `v1 → v2`、分流 Argo DAG Runner、模型和已完成的评估报告）：
```bash
.venv/bin/python .agents/skills/seed-demo-data/scripts/seed_demo.py
```
*（脚本完全幂等，重复执行不会产生脏数据。默认管理员账号 `admin` / `AdminPass123!`，访问 `http://127.0.0.1:5173/`。）*

### 正式环境部署（Docker Compose）
正式环境的启动入口是 **Docker Compose**，包含 **API**、**Web**、**Worker** 和 **Scheduler**（Scheduler 按计划向 RabbitMQ 投递，Worker 消费任务）：
1. 将根目录的 [.example_env](.example_env) 复制为 `.env`，填写 PostgreSQL、对象存储（endpoint、region、bucket 与访问凭据）以及 RabbitMQ 连接。*（单独运行 Web 和 API 时 RabbitMQ 可留空。）*
2. 按照[Compose 启动与验证](deploy/README.md)启动服务。
3. 打开部署站点的 `/cli` 下载跨平台 Python 客户端（详见[CLI 使用说明](apps/cli/README.md)）。

---

## 🧭 仓库导航

| 入口 | 内容 |
| --- | --- |
| [发版记录](releases/README.md) · [v1.0.3](releases/1.0.3.md) | 按版本号归档的正式发版说明目录（`releases/<x.y.z>.md`）、核心能力清单与验证证据 |
| [本地开发](dev/README.md) · [正式部署](deploy/README.md) | 源码热重载、服务联调与 Compose 配置 |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) · [MCP](apps/mcp/README.md) | 服务端、浏览器界面、命令行入口和 MCP 服务端 |
| [Worker 与 Scheduler](apps/api/workers/README.md) | 后台任务、定时投递与链路验证 |
| [共享契约](packages/contracts/README.md) | 跨进程交换格式与参考样例 |
| [架构设计](harness/plan/release_1.0.0/architecture.md) · [开发指南](AGENTS.md) | 模块职责、工程约定和验证方式 |

## 许可证

CEDAR 采用 [Apache 许可证 2.0（Apache-2.0）](LICENSE)。
