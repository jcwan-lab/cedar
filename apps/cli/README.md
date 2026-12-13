# CEDAR 命令行客户端（CLI）

**现在能做什么**：CEDAR CLI 是一个零第三方依赖的单文件 Python `zipapp`（`cedar-cli.pyz`），覆盖 **认证与工作区、项目与任务、模板与对话图、数据集与血缘、Runner/模型与 Argo 评估** 全部核心模块的只读查询与任务发起。

所有命令成功时仅向 `stdout` 输出结构化 JSON（退出码 `0`），错误诊断写入 `stderr`（退出码 `1`），非常适合交由本地 **Agent** 批量检索、汇总分析与自动化发起任务。

## 获取与运行方式

- **从站点下载（推荐）**：打开部署站点的左侧 **CLI Client**（`/cli`）下载 `cedar-cli.pyz`，使用 Python 3.12+ 运行：
  ```bash
  python3 cedar-cli.pyz --help
  ```
- **从仓库源码运行**：
  ```bash
  .venv/bin/python -m apps.cli --help
  ```

---

## 分模块命令速查

### 1. 认证与工作区（`health` · `login` · `whoami` · `workspace`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz health --api-url http://127.0.0.1:8000` | 检查后端健康状态，返回 `{"status": "ok"}` |
| 发起 | `python3 cedar-cli.pyz login --api-url http://127.0.0.1:8000 --username admin` | 登录并保存 CLI Bearer 会话 |
| 读取 | `python3 cedar-cli.pyz whoami` | 查看当前用户与激活工作区 |
| 读取 | `python3 cedar-cli.pyz workspace list` | 列出当前账号可访问的工作区 |
| 发起 | `python3 cedar-cli.pyz workspace use demo-lab` | 按 slug 或 UUID 切换默认工作区 |
| 发起 | `python3 cedar-cli.pyz logout` | 撤销当前 CLI 会话 |

### 2. 项目与任务协作（`project` · `task`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz project list` | 列出当前工作区内的全部标注项目 |
| 读取 | `python3 cedar-cli.pyz project batches --project <PROJECT_ID>` | 查看指定项目下的批次列表 |
| 读取 | `python3 cedar-cli.pyz project queues` | 读取 My Tasks 队列及每个步骤（标注/审核/验收）的进度计数 |
| 发起 | `python3 cedar-cli.pyz task claim --batch <BATCH_ID> --step <STEP_ID>` | 原子领取下一条待办任务并返回租约代次 |
| 发起 | `python3 cedar-cli.pyz task submit --attempt <ATTEMPT_ID> --generation 1 --payload ./annotation.json` | 提交标注结果并流转到下一阶段 |

### 3. 低代码模板与对话图（`template` · `dialogue`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz template list` | 列出模板及各版本状态 |
| 读取 | `python3 cedar-cli.pyz template validate --template <TPL_ID> --version <VER_ID> --sample ./sample.json` | 按模板契约校验本地 JSON 样本 |
| 发起 | `python3 cedar-cli.pyz template publish --template <TPL_ID> --version <VER_ID>` | 发布冻结模板版本 |
| 读取 | `python3 cedar-cli.pyz dialogue validate --file ./dialogue.json` | 校验多轮分支对话图连线与端口合法性 |
| 读取 | `python3 cedar-cli.pyz dialogue diff --left ./a.json --right ./b.json` | 对比两份对话图的结构差异 |
| 读取 | `python3 cedar-cli.pyz dialogue export --batch <BATCH_ID> --format cedar_exchange_v1` | 导出无损对话完整包或标准 OpenAI JSONL |

### 4. 数据集、冻结版本、血缘与导出（`dataset`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz dataset list` | 按目录权限列出可访问的数据集 |
| 读取 | `python3 cedar-cli.pyz dataset versions --purpose test` | 列出冻结版本（`train` / `test`）及其 `manifest_digest` |
| 读取 | `python3 cedar-cli.pyz dataset lineage --version <DATASET_VERSION_ID>` | 查询跨模块血缘（版本派生链 + 上游项目修订 + 下游导出与评测） |
| 发起 | `python3 cedar-cli.pyz dataset publish --dataset <DATASET_ID> --purpose train --split-batch split-01` | 发布冻结版本并做 train/test 互斥校验 |
| 发起 | `python3 cedar-cli.pyz dataset export --version <DATASET_VERSION_ID> --format csv --recipe train-v1` | 发起异步训练集反映射导出任务并等待签名下载 URL（加 `--no-wait` 立即返回） |

### 5. Runner、模型与 Argo 评估（`runner` · `model` · `eval`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz runner list` | 列出已注册 Argo Runners 及其 WorkflowTemplate 版本 |
| 读取 | `python3 cedar-cli.pyz model list` | 列出模型版本库（托管服务版本 / `@sha256` 容器镜像） |
| 发起 | `python3 cedar-cli.pyz eval run --dataset-version <TEST_VER_ID> --model-version <MODEL_VER_ID> --runner-version <RUNNER_VER_ID> --inputs '{"language":"en"}'` | 绑定冻结测试集版本发起新的 Argo 评估任务 |
| 发起 | `python3 cedar-cli.pyz eval trigger --run <RUN_ID>` | 立即触发排队中的评估任务（`eval rerun --run <RUN_ID>` 可发起重跑） |
| 读取 | `python3 cedar-cli.pyz eval list` | 列出当前工作区的评估任务 |
| 读取 | `python3 cedar-cli.pyz eval status --run <RUN_ID>` | 查询评估任务状态与 Attempt 详情 |
| 读取 | `python3 cedar-cli.pyz eval report --run <RUN_ID>` | 拉取汇总指标（如 WER）、告警与逐条样本预测结果 |
