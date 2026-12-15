# CEDAR 命令行客户端（CLI）

**现在能做什么**：CEDAR CLI 是一个零第三方依赖的单文件 Python `zipapp`（`cedar-cli.pyz`），兼容 Python 3.9+（推荐 3.12+），覆盖 **认证与工作区、项目/统计/导出与任务审核、统一后台作业时间线、模板与对话图、数据集/目录/冻结版本/血缘/导出、Runner/模型与 Argo 评估（含双语报告导出、对比与节点日志）** 全部核心模块。

所有命令成功时仅向 `stdout` 输出结构化 JSON（退出码 `0`），错误诊断（支持 CEDAR 业务错误与 FastAPI 422 校验明细）写入 `stderr`（退出码 `1`），适合本地脚本与 Agent 自动化调用。

## 获取、构建与运行

- **从部署站点下载（推荐）**：打开左侧 **CLI Client**（`/cli`）或请求 `/downloads/cedar-cli.pyz` 下载：
  ```sh
  python3 cedar-cli.pyz --version
  python3 cedar-cli.pyz --help
  ```
- **本地打包单文件 `zipapp`**：
  ```sh
  python3 apps/cli/build_bundle.py ./cedar-cli.pyz
  ```
- **从仓库源码直接运行**：
  ```sh
  .venv/bin/python -m apps.cli --help
  ```

## 通用环境变量与会话配置

| 变量 | 说明 | 优先级 |
| --- | --- | --- |
| `CEDAR_API_URL` | 默认 API 根地址（如 `http://127.0.0.1:8000`） | `--api-url` > `CEDAR_API_URL` > `session.json` > `http://127.0.0.1:8000` |
| `CEDAR_TOKEN` | 直接传入 CLI Bearer Token，用于无状态 CI / Agent 运行 | `CEDAR_TOKEN` > `session.json` |
| `CEDAR_WORKSPACE` | 默认工作区 UUID | `--workspace` > `CEDAR_WORKSPACE` > `session.json` |
| `CEDAR_CONFIG_DIR` | 会话文件 `session.json` 存放目录（默认 `~/.config/cedar`） | — |

常用查询与提交子命令均支持 `--workspace <UUID>`、`--api-url <URL>` 与 `--timeout <SEC>`（异步导出命令中的 `--timeout` 表示轮询超时秒数，默认 `60`）。

---

## 分模块命令速查

### 1. 认证与工作区（`health` · `login` · `whoami` · `workspace` · `logout`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz --version` | 输出客户端版本号（`cedar 1.0.1`） |
| 读取 | `python3 cedar-cli.pyz health --api-url http://127.0.0.1:8000` | 检查后端健康状态，返回 `{"status": "ok"}` |
| 发起 | `python3 cedar-cli.pyz login --api-url http://127.0.0.1:8000 --username admin` | 登录并保存 CLI Bearer 会话到 `session.json` |
| 读取 | `python3 cedar-cli.pyz whoami` | 查看当前用户与激活工作区 |
| 读取 | `python3 cedar-cli.pyz workspace list` | 列出当前账号可访问的工作区 |
| 发起 | `python3 cedar-cli.pyz workspace use demo-lab` | 按 slug 或 UUID 切换默认工作区 |
| 发起 | `python3 cedar-cli.pyz logout` | 撤销当前 CLI 会话 |

### 2. 项目管理、异步导出与任务协作（`project` · `task`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz project list` | 列出当前工作区内的全部标注项目 |
| 读取 | `python3 cedar-cli.pyz project batches --project <PROJECT_ID>` | 查看指定项目下的批次列表 |
| 读取 | `python3 cedar-cli.pyz project queues` | 读取 My Tasks 队列及各步骤（标注/审核/验收）进度计数 |
| 读取 | `python3 cedar-cli.pyz project overview --project <PROJECT_ID>` | 查看项目总览计数与整体进度 |
| 读取 | `python3 cedar-cli.pyz project details --project <PROJECT_ID> [--batch <B>] [--step <S>] [--status <ST>] [--search <Q>] [--user <U>]` | 按条件筛选项目样本明细 |
| 读取 | `python3 cedar-cli.pyz project metrics --project <PROJECT_ID> [--batch <B>] [--step <S>] [--search <Q>] [--user <U>]` | 查询项目产出与质量指标 |
| 发起 | `python3 cedar-cli.pyz project export --project <PROJECT_ID> --mode download [--batch <B>] [--status accepted] [--format jsonl] [--no-attachments] [--no-wait] [--timeout 60] [--out ./project.zip]` | 发起项目异步导出或迁移（`--mode migrate --target-dataset <DS_ID>`）；传 `--out` 时下载落盘并校验 SHA-256 |
| 读取 | `python3 cedar-cli.pyz project exports --project <PROJECT_ID>` | 列出该项目的异步导出与迁移任务记录 |
| 发起 | `python3 cedar-cli.pyz task claim --batch <BATCH_ID> --step <STEP_ID>` | 原子领取下一条待办任务并返回租约代次 |
| 发起 | `python3 cedar-cli.pyz task submit --attempt <ATTEMPT_ID> --generation 1 --payload ./annotation.json` | 提交标注结果并流转到下一阶段 |
| 发起 | `python3 cedar-cli.pyz task review --attempt <ATTEMPT_ID> --generation 1 --approved` | 审核通过（或 `--reject [--return-to-step <STEP_ID>] [--reason "..."]` 驳回返修） |

### 3. 统一后台作业与时间线（`job`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz job list [--subject-type <TYPE>] [--subject-id <ID>] [--status running] [--limit 50]` | 列出工作区内的后台作业（支持按主题类型、主题 ID、状态筛选） |
| 读取 | `python3 cedar-cli.pyz job status --job <JOB_ID>` | 查看指定作业的完整状态、进度百分比与 `events` 事件时间线 |

### 4. 低代码模板与对话图（`template` · `dialogue`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz template list` | 列出模板及各版本状态 |
| 读取 | `python3 cedar-cli.pyz template validate --template <TPL_ID> --version <VER_ID> --sample ./sample.json` | 按模板契约校验本地 JSON 样本 |
| 发起 | `python3 cedar-cli.pyz template publish --template <TPL_ID> --version <VER_ID>` | 发布冻结模板版本 |
| 读取 | `python3 cedar-cli.pyz dialogue validate ./dialogue.json` | 校验多轮分支对话图连线与端口合法性（`valid` 为 `false` 返回退出码 `1`） |
| 读取 | `python3 cedar-cli.pyz dialogue diff ./a.json ./b.json` | 对比两份对话图的结构差异（存在差异返回退出码 `1`） |
| 读取 | `python3 cedar-cli.pyz dialogue export --revisions <REV_ID1>,<REV_ID2> --out-dir ./exchange_pkg` | 导出无损 `cedar-exchange-v1` 包（生成 `manifest.json`、`samples.jsonl`、`conversations.jsonl`） |

### 5. 数据集、目录、冻结版本、血缘与导出（`dataset`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz dataset list [--folder <FOLDER_ID>] [--limit 50] [--offset 0]` | 按目录权限列出可访问的数据集 |
| 读取 | `python3 cedar-cli.pyz dataset folders` | 列出当前账号可访问的数据集目录树 |
| 读取 | `python3 cedar-cli.pyz dataset versions [--purpose test] [--dataset <DATASET_ID>]` | 列出冻结版本（`train` / `test`）及其 `manifest_digest` |
| 读取 | `python3 cedar-cli.pyz dataset version-members --version <VER_ID> [--search <Q>] [--diff-status added\|modified\|unchanged] [--limit 20] [--offset 0]` | 分页查看冻结版本成员及其相对基线版本的差异状态 |
| 读取 | `python3 cedar-cli.pyz dataset lineage --version <DATASET_VERSION_ID>` | 查询跨模块血缘（版本派生链 + 上游项目修订 + 下游导出与评测） |
| 发起 | `python3 cedar-cli.pyz dataset publish --dataset <DATASET_ID> --purpose train [--parent-version <VER_ID>] [--split-batch split-01] [--split-seed 42] [--source-items <ID1,ID2>]` | 发布冻结版本并执行 train/test 互斥校验 |
| 发起 | `python3 cedar-cli.pyz dataset export --version <DATASET_VERSION_ID> --format csv --recipe train-v1 [--mapping-file ./map.json] [--no-attachments] [--no-wait] [--timeout 60] [--out ./export.zip]` | 发起异步训练集导出任务；默认等待完成（超时返回非 `0` 并输出 `export_id`/`job_id`），传 `--out` 时落盘并校验 SHA-256 |
| 读取 | `python3 cedar-cli.pyz dataset exports` | 列出当前工作区的训练导出记录 |
| 读取 | `python3 cedar-cli.pyz dataset export-status --export <EXPORT_ID> [--out ./export.zip]` | 查询单条导出记录状态，传 `--out` 时下载产物并校验 SHA-256 |

### 6. Runner、模型与 Argo 评估（`runner` · `model` · `eval`）

| 类型 | 命令 | 说明 |
| --- | --- | --- |
| 读取 | `python3 cedar-cli.pyz runner list` | 列出已注册 Argo Runners 及其 WorkflowTemplate 版本 |
| 读取 | `python3 cedar-cli.pyz model list` | 列出模型版本库（托管服务版本 / `@sha256` 容器镜像） |
| 发起 | `python3 cedar-cli.pyz eval run --dataset-version <TEST_VER_ID> --model-version <MODEL_VER_ID> --runner-version <RUNNER_VER_ID> --inputs '{"language":"en"}'` | 绑定冻结测试集版本发起新的 Argo 评估任务 |
| 发起 | `python3 cedar-cli.pyz eval trigger --run <RUN_ID>` | 立即触发排队中的评估任务 |
| 发起 | `python3 cedar-cli.pyz eval rerun --run <RUN_ID>` | 为评估任务发起新的 Attempt 重跑 |
| 发起 | `python3 cedar-cli.pyz eval cancel --run <RUN_ID>` | 取消排队中或运行中的评估任务 |
| 读取 | `python3 cedar-cli.pyz eval list` | 列出当前工作区的评估任务 |
| 读取 | `python3 cedar-cli.pyz eval status --run <RUN_ID>` | 查询评估任务状态与 Attempt 详情 |
| 读取 | `python3 cedar-cli.pyz eval report --run <RUN_ID> [--attempt <ATTEMPT_ID>]` | 拉取汇总指标（如 WER）、告警与逐条样本预测结果 |
| 读取 | `python3 cedar-cli.pyz eval report-export --run <RUN_ID> [--locale en\|zh-CN] [--format markdown\|json] [--attempt <ATTEMPT_ID>] [--out ./report.md]` | 导出中/英文评估报告（Markdown 或 JSON），传 `--out` 直接写入本地文件 |
| 读取 | `python3 cedar-cli.pyz eval compare --left <RUN_ID_A> --right <RUN_ID_B>` | 对比两次评估任务的指标与样本差异 |
| 读取 | `python3 cedar-cli.pyz eval pipeline --run <RUN_ID> [--attempt <ATTEMPT_ID>]` | 查看 Argo DAG Pipeline 各节点状态与阶段快照 |
| 读取 | `python3 cedar-cli.pyz eval logs --run <RUN_ID> --node <NODE_NAME> [--attempt <ATTEMPT_ID>]` | 拉取指定 Argo 节点的执行日志 |
