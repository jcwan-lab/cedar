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

> **当前进度**：API 健康检查、支持中英文切换的 Web 入口和 CLI 已可在本地运行。Compose 同时提供 Taskiq Worker 和 Scheduler。详见[本地源码开发](dev/README.md)与[版本计划](harness/plan/release_1.0.0/README.md)。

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
