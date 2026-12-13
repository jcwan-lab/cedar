---
name: seed-demo-data
description: Initialize complete, idempotent demo data across every CEDAR module (Workspace & Users, Template, 3-stage Project/Batch with playable WAV audio, Datasets with v1->v2 Lineage & Export, branching Argo DAG Runner, Model, and completed Evaluation Run) after cloning the repository locally.
---

# CEDAR Demo Data Initializer (`seed-demo-data`)

拉取 CEDAR 仓库并在本地启动服务后，运行此技能可**一键初始化全模块可浏览的演示数据**（幂等执行，重复运行不会产生重复数据）。

## 适用时机

- 刚将仓库克隆到本地、执行 `./dev/start.sh` 后，页面为空，希望快速体验完整链路；
- 需要在一套干净的本地环境中演示 **标注模板 → 三阶段项目（标注/审核/验收）→ 数据集版本与血缘 → 分流 Argo Runner DAG → 模型评估报告**。

## 前置条件

1. 本地 PostgreSQL 已启动且已完成迁移（`.venv/bin/alembic upgrade head`）。
2. 本地 API 与 Web 服务已启动（运行 `./dev/start.sh`，API 监听 `http://127.0.0.1:8000`，Web 监听 `http://127.0.0.1:5173`）。

## 执行步骤

在仓库根目录执行配套脚本：

```bash
.venv/bin/python .agents/skills/seed-demo-data/scripts/seed_demo.py
```

如需自定义 API 地址或管理员账号，可传入参数：

```bash
.venv/bin/python .agents/skills/seed-demo-data/scripts/seed_demo.py \
  --api-base http://127.0.0.1:8000 \
  --admin-user admin \
  --admin-password AdminPass123! \
  --workspace-slug demo-lab
```

**预期输出**：脚本依次打印 6 个模块的初始化结果（首次运行显示 `created`，重复运行显示 `reused`），并在末尾输出登录账号与 Web 访问地址。

## 初始化内容一览

| 模块 | 初始化内容 | 在 Web 端查看位置 |
| --- | --- | --- |
| **账号与工作区** | 平台管理员 `admin` / `AdminPass123!`、工作区 `CEDAR Demo Lab (demo-lab)`，以及演示成员 `demo_annotator`、`demo_reviewer` | 左上角工作区切换 / **User ACL** |
| **标注模板** | 已发布的 `ASR Quickstart Template`（音频播放器 + 转写文本） | **Templates** |
| **标注项目（2 个）** | ① `ASR Corpus Curation (Completed)`：已完成三阶段（标注→审核→验收，含 1 次打回返工），作为数据集与血缘的完整上游来源；<br>② `ASR Live Labeling Sandbox`：进行中的体验项目（含待标注、待审核、待验收样本与真实可播放 `.wav` 音频），供用户直接在工作台试听、存草稿与提交，不污染已冻结数据集 | **My Tasks** / **Projects** |
| **数据集与导出** | 目录 `ASR-Quickstart → Training / Testset`；训练集 `v1 → v2` 版本派生与 CSV 训练清单导出；测试集 `v1` | **Datasets**（含 **Frozen Versions → 血缘** 与 **Exports**） |
| **Runner 与模型** | `ASR Branching WER Runner`（内置 `prepare → [predict-a, predict-b] → score` 分流汇合 Argo DAG）+ 模型 `Whisper-Demo-v3 (v3.0)` | **Runners**（点击 **查看 DAG**） |
| **模型评估** | 绑定测试集 `v1` 的已完成 Argo 评估任务，含 WER 指标、逐条预测与中英文报告 | **Evaluations**（点击 **Argo 实时视图 / 输出结果**） |

## 排障提示

- **`Connection refused`**：请先运行 `./dev/start.sh` 确认 `http://127.0.0.1:8000/api/health` 返回 `{"status":"ok"}`。
- **数据库缺表或字段报错**：请先执行 `.venv/bin/alembic upgrade head` 同步最新迁移。
