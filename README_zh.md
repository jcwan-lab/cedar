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

**CEDAR** 是一个面向通用标注场景的开源低代码平台，目标是让团队通过配置模板完成数据标注，把通过审核的结果发布成可追溯的数据集版本，再通过 **Argo Workflows** 运行适合自己模型的评估流程。

| 字母 | 含义 | 对应的平台能力 |
| --- | --- | --- |
| **C** | **Curation · 数据整理** | 导入样本、映射字段和预标注，把合格数据归入目标数据集 |
| **E** | **Evaluation · 模型评估** | 用冻结的测试集运行模型，记录预测、指标和逐条结果 |
| **D** | **Datasets · 数据集** | 管理训练集、测试集及其版本，保存每次发布的成员清单 |
| **A** | **Annotation · 标注** | 用低代码模板定义标什么、怎样呈现，再按项目分派标注和审核 |
| **R** | **Revisions · 修订** | 保留每次提交及其来源，让一条评估结果能追到当时采用的标注 |

> **当前阶段**：**Release 1.0.0-alpha（本地全链路可运行且已通过端到端验证）** — 详见下方[开发进度与当前能力](#-开发进度与当前能力)、[本地源码开发](dev/README.md)与[版本计划](harness/plan/release_1.0.0/README.md)。

---

## 📊 开发进度与当前能力

> 本章节用于向社区同步 CEDAR **当前已经能做什么** 以及 **正在推进 / 规划中的能力**，并随每次版本迭代实时更新。*（最近更新：2026-12-13 · Release 1.0.0 核心闭环已完成）*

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

### 🚧 进行中与后续规划

- [ ] **Kubernetes / Helm 生产部署模板**：补充连接真实 Argo Workflows 集群（`CEDAR_ARGO_MODE=http`，HTTP 客户端与 `WorkflowTemplate` 同步已实现）与外部 S3/MinIO 对象存储（`S3ObjectStorage` AWS SigV4 后端已实现）的 Helm Chart。
- [ ] **企业级 OIDC / SSO 登录**：在现有 Argon2id 账号与一次性限时邀请/密码重置 Token 基础上，支持对接外部统一身份认证。
- [ ] **大规模性能压测基准**：补齐超大图对话画布平移与大批量导入的自动化浏览器压测报告。
- [ ] **更多内置评估指标与评分器模板**：在 ASR WER 与对话评测之外扩展更多领域开箱即用的 Runner 模板。

---

## ✨ 核心特性

### 1. 用低代码模板适配通用标注场景
CEDAR 用一套工作台覆盖不同团队的标注需求。模板作者配置样本的输入字段、标注控件、选项、校验和布局，并用一条真实形态的样本预览效果：
- **意图分类**：组合一段文本和一个选项框即可快速上线。
- **语音转写（ASR）**：组合音频播放器、时间区间和转写框。
- **带工具调用的多轮对话**：使用内置 **Dialogue** 模板，在图上编辑消息、分支和工具结果；对话完整标注包还保留左右端口、横向连线和分支顺序，方便导出后在新项目中还原。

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
完整环境准备与联调说明见[首次安装与本地联调](dev/README.md)。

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
| [本地开发](dev/README.md) · [正式部署](deploy/README.md) | 源码热重载、服务联调与 Compose 配置 |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) | 服务端、浏览器界面和命令行入口 |
| [Worker 与 Scheduler](apps/api/workers/README.md) | 后台任务、定时投递与链路验证 |
| [共享契约](packages/contracts/README.md) | 跨进程交换格式与参考样例 |
| [架构设计](harness/plan/release_1.0.0/architecture.md) · [开发指南](AGENTS.md) | 模块职责、工程约定和验证方式 |
