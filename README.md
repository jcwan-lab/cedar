# CEDAR

**CEDAR** 的全称是 **Curation and Evaluation of Datasets with Annotation Revisions**。它是一个面向通用标注场景的开源低代码平台，目标是让团队通过配置模板完成数据标注，把通过审核的结果发布成可追溯的数据集版本，再通过 Argo Workflows 运行适合自己模型的评估流程。

| 字母 | 含义 | 对应的平台能力 |
| --- | --- | --- |
| **C** | Curation · 数据整理 | 导入样本、映射字段和预标注，把合格数据归入目标数据集 |
| **E** | Evaluation · 模型评估 | 用冻结的测试集运行模型，记录预测、指标和逐条结果 |
| **D** | Datasets · 数据集 | 管理训练集、测试集及其版本，保存每次发布的成员清单 |
| **A** | Annotation · 标注 | 用低代码模板定义标什么、怎样呈现，再按项目分派标注和审核 |
| **R** | Revisions · 修订 | 保留每次提交及其来源，让一条评估结果能追到当时采用的标注 |

**当前进度**：API 健康检查、支持中英文切换的 Web 入口和 CLI 已可在本地运行。Compose 同时提供 Taskiq Worker 和 Scheduler。下文介绍首版的产品设计与开发范围。[本地源码开发](dev/README.md) · [版本计划](agent/plan/release_1.0.0/README.md)

## 运行与配置

本地开发时，在一个终端运行 `./dev/start.sh` 启动 API 和 Web，保存源码后自动重载。需要后台任务时，使用 `./dev/start.sh --with-jobs` 一起启动 Worker 和 Scheduler。[首次安装与本地联调](dev/README.md)

正式环境的启动入口是 **Docker Compose**，包含 API、Web、Worker 和 Scheduler。Scheduler 按计划向 RabbitMQ 投递，Worker 消费任务。首次配置时，将根目录的 [.example_env](.example_env) 复制为 `.env`。PostgreSQL 连接、对象存储的 endpoint、region、bucket 和访问凭据，以及 RabbitMQ 连接都在部署环境的 `.env` 中填写。仓库忽略 `.env`，示例文件只列变量名和用途。完整启动需配置 RabbitMQ，可使用已有服务或部署文档提供的本机组合。单独运行 Web 和 API 可留空。[Compose 启动与验证](deploy/README.md)

用户打开部署站点的 `/cli` 即可下载跨平台 Python 客户端，查看快速开始和可用命令。客户端随 Web 镜像分发，下载地址与部署站点同源。[CLI 使用说明](apps/cli/README.md)

## 用低代码模板适配通用标注场景

CEDAR 希望用一套工作台覆盖不同团队的标注需求。模板作者配置样本的输入字段、标注控件、选项、校验和布局，并用一条真实形态的样本预览效果。已有控件能表达的任务，可以通过组合和配置接入；遇到新的交互形态，则扩展组件或渲染器，继续复用项目分派、草稿、审核和版本管理。

例如，意图分类可以用一段文本和一个选项框；语音转写可以组合音频播放器、时间区间和转写框；带工具调用的多轮对话则使用内置 Dialogue 模板，在图上编辑消息、分支和工具结果。上传已有标注时，将源字段映射到模板，就能在同一个编辑器里预览并继续修改。对话完整标注包还保留左右端口、横向连线和分支顺序，方便导出后在新项目中还原。[模板与数据契约](agent/plan/release_1.0.0/data.md) · [标注交换与预标注回显](agent/plan/release_1.0.0/annotation-exchange.md)

## 从标注项目形成可复用的数据集

项目按批次组织样本，每个批次固定模板版本和标注、审核步骤。审核通过后，数据负责人可以把指定修订归入同模板的数据集，这一步称为**数据回归**。发布版本时冻结样本清单和对应修订。即使后来改了某条转写，之前发布的测试集仍能读到当时的参考答案。

- **训练集**由于尊重算法工程师个人训练模型的工作流，所以平台只做记录使用的数据版本、字段映射、导出格式和登记的训练方案。
- **测试集**交给评估流程。报告关联测试集、模型和评估方案的具体版本，可以从汇总指标下钻到某条样本，核对输入、参考答案与预测。[数据集版本设计](agent/plan/release_1.0.0/version-hash.md)

## 用 Argo 适配基于数据集的模型评估

不同模型的输入、推理环境和评分方式差别很大。CEDAR 使用 **Runner** 封装一份可复用、有版本的评估方案。维护者用 Argo 的 `WorkflowTemplate` 编排数据准备、模型推理和评分步骤，声明镜像、CPU/GPU 资源、步骤依赖和输出格式。运行评估的人只需选择兼容的测试集版本、模型版本和 Runner，再填写方案需要的参数。重复运行同一方案时可以直接引用它，省去逐次编写 YAML 的工作。

以 ASR 为例，Runner 可以先读取测试清单，再用选定模型转写音频，最后逐条对照参考文本计算词错误率（WER）。换成文本分类任务，维护者可以发布另一份 Runner，将推理和评分换成标签预测与分类指标。两个流程沿用相同的数据版本、运行记录和报告入口，团队保留对模型执行方式的控制。[Runner 与评估设计](agent/plan/release_1.0.0/evaluation.md)

## 仓库导航

| 入口 | 内容 |
| --- | --- |
| [本地开发](dev/README.md) · [正式部署](deploy/README.md) | 源码热重载、服务联调与 Compose 配置 |
| [API](apps/api/README.md) · [Web](apps/web/README.md) · [CLI](apps/cli/README.md) | 服务端、浏览器界面和命令行入口 |
| [Worker 与 Scheduler](workers/README.md) | 后台任务、定时投递与链路验证 |
| [共享契约](packages/contracts/README.md) | 跨进程交换格式与参考样例 |
| [架构设计](agent/plan/release_1.0.0/architecture.md) · [开发指南](AGENTS.md) | 模块职责、工程约定和验证方式 |
