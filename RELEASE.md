# CEDAR Releases

本文件记录 CEDAR 每个正式版本的核心能力、架构变更与验证证据。后续 `v1.0.1`、`v1.0.2` 及各次发布均按时间倒序追加在此文件中。

---

## v1.0.0 (2026-12-14)

> **Git Tag**：`v1.0.0`（由 `release/1.0.0` 合并至 `main`）  
> **适用读者**：首次接入 CEDAR 的开源用户、负责本地/生产部署的运维人员，以及参与后续迭代的贡献者。

**CEDAR 1.0.0** 是首个端到端可运行、全链路闭环的正式发布版本，完整打通了 **低代码多模态标注 → 三阶段协同审核 → 数据集目录治理与不可变冻结版本 → Argo Workflows 模型评估 → 异步任务时间线与 Agent 友好 CLI** 五大核心链路。

### 🎯 核心能力

#### 1. 账号权限与多工作区治理（Access & Multi-Workspace ACL）
- **平台初始化与双端认证**：支持平台管理员首次引导（Bootstrap）、多工作区切换、成员邀请与模块级可见性开关；Web 端采用 `HttpOnly Cookie + CSRF`，CLI 端采用 `Bearer Token`。
- **安全与会话吊销**：内置 Argon2id 密码哈希、登录限流、一次性限时邀请 / 重置密码 Token；成员停用或改密时即时吊销全量活跃会话。

#### 2. 低代码模板构建与丰富标注形态（Templates & Multi-Modal Annotation）
- **拖拽式低代码模板设计器**：自由编排输入组件（单/多音频、文本、图片、JSON）与标注控件（文本框、单选/多选、数值、布尔、时间区间），支持在发布前使用真实样例进行 **实时 UI 组件预览**。
- **不可变版本与破坏性变更校验**：模板版本发布（`v1`、`v2`…）后不可篡改；派生新版本时自动检测 Schema 破坏性变更，并与目录、数据集及评估 Runner 的兼容版本约束联动。
- **内置树节点 Dialogue 对话图画布**：支持可视化编排多轮分支对话、System Prompt、LLM 工具注册与未注册调用校验（`LLM Tool` + 一键注册）、节点级 Loss 开关与分支排序，支持 `cedar-exchange-v1` 与标准 OpenAI JSONL 无损导出/再导入。
- **ASR 语音转写工作台**：内联 HTML5 音频播放、转写输入框、自动续期领取租约、活跃工时计时与服务端草稿自动恢复。

#### 3. 三阶段标注协作与项目管理（Projects & My Tasks）
- **标注 → 审核 → 验收全链路**：支持按项目聚合展开的 **My Tasks** 任务队列、步骤级进度条上下同步、动态配置 **Batch Claim（批量领取）** 条数、个人已领取列表（`My Claimed Tasks`）以及打回返工（Returned）修订链。
- **项目配置与源数据溯源**：支持 Project Edit 动态编辑基础信息与步骤参数；项目 Overview 卡片直接展示来源模板并提供原始导入数据 `.zip` 一键下载。
- **多标签页与侧边栏交互**：高频独立上下文（画布标注、数据集明细、评估流水线等）支持新标签页深链打开，深链进入时左侧导航栏自动收起并支持随时手动展开/折叠。

#### 4. 数据集目录治理、版本化草稿与全链路血缘（Datasets & Lineage）
- **多级目录树与模板强绑定**：首页直接展开多级 Folder 目录树，创建/编辑目录强制绑定模板；目录权限沿父级继承且兄弟目录天然隔离。
- **版本级读写边界与并发保护**：
  - **Working Draft（工作区草稿）**：整体可编辑，新标签页打开完整模板画布（树节点对话画布或结构化表单），草稿保存受数据库行锁（`SELECT ... FOR UPDATE`）、乐观锁（`expected_version` CAS）与 `request_id` 幂等保护。
  - **Frozen Versions（冻结版本 `v1`、`v2`…）**：整体严格只读，采用 3 层 SHA-256 内容寻址哈希，支持 `v1 → v2` 派生血缘、`train / test` 拆分防泄漏校验与跨模块血缘追踪。
- **精简行内操作**：每个数据集行提供 3 个直观高亮图标按钮：**编辑基本信息**（`PATCH /datasets/{id}`）、**版本管理与血缘（含发布新版本）**、**行内版本切换器（含草稿与全部已发布版本）**。

#### 5. Argo-Native 模型评估与模型-Runner 联动（Runners, Models & Evaluations）
- **可视化 Argo DAG 编排画布**：支持任意多分支分流（Fan-out）与汇合（Fan-in）、自动成环校验、`@sha256` 镜像固定与运行时参数表单。
- **Model ↔ Runner ↔ Evaluation 强联动**：创建 Runner 版本时绑定目标 Model 与兼容模板版本，发起评估时自动按绑定关系筛选可用模型版本并在后端强制校验，避免跨模态/跨模型误评。
- **实时 DAG 观测与报告导出**：默认以完整 DAG 视图展示，点击任意节点先展示 Summary 再切换 Logs / I/O / Manifest；支持 WebSocket 实时追踪、逐条样本指标（如 ASR WER）下钻及中英文评测报告导出。

#### 6. 异步任务时间线、ZIP 导出与 Agent 友好 CLI
- **统一异步作业体系**：基于 PostgreSQL Outbox + Taskiq Worker/Scheduler，配合全站实时 **Async Timeline**（`/jobs/ws` + 成功/失败提醒）。
- **异步导出与附件打包**：项目导出（Download / Migrate）与数据集导出均为异步队列任务，展示创建者、创建时间与完成度，支持勾选是否打包媒体附件并统一交付 `.zip` 归档。
- **零依赖跨平台 CLI**：结构化 JSON 输出至 `stdout`，适合与本地 Coding/Data Agent 配合完成海量数据抽检、归集与自动化校验。

### 🛠️ 快速体验

```bash
# 1. 一键启动本地热重载 API (8000) 与 Web (5173)
./dev/start.sh

# 2. 初始化全模块演示数据（幂等，含 ASR 与 LLM 对话树示例）
.venv/bin/python .agents/skills/seed-demo-data/scripts/seed_demo.py
```

访问 `http://127.0.0.1:5173/`，使用演示管理员账号 `admin` / `AdminPass123!` 登录。更多开发与 Docker Compose 部署说明请参见 [README.md](README.md)（[中文版](README_zh.md)）、[dev/README.md](dev/README.md) 与 [deploy/README.md](deploy/README.md)。

### ✅ 发布前验证与安全检查

| 检查项 | 结果 | 说明 |
| --- | --- | --- |
| **后端测试套件** | 通过 | `.venv/bin/pytest -q` 全量 **71 passed**（涵盖鉴权、模板、三阶段工作流、数据集版本/血缘、Argo 评估、异步作业与发布回归） |
| **前端类型与生产构建** | 通过 | `npm --prefix apps/web run build`（`tsc --noEmit && vite build`）零错误通过 |
| **端到端手工浏览验收** | 通过 | 本地 `./dev/start.sh` 实机验收 Projects、My Tasks、Templates、Datasets（含 Dialogue 画布与版本切换）、Runners、Evaluations 与 Async Timeline |
| **仓库敏感信息与凭证审计** | 通过 | 全量扫描当前工作区与 Git 历史：无 `.env`、无私钥/Token/云凭证、无本机绝对路径残留；`.example_env` 均为安全空占位符 |

### 🧭 后续路线图（1.0.x / 1.1+）

- **Kubernetes / Helm 生产部署模板**：补齐对接外部 Argo Workflows 集群与 S3/MinIO 对象存储的开箱即用 Helm Chart。
- **企业级 OIDC / SSO 登录**：在现有 Argon2id 与一次性限时 Token 之外扩展统一身份认证接入。
- **超大规模画布与导入压测**：完善千节点级对话树与大批量预标注导入的自动化性能基准。
- **更多内置评估模板**：扩展 ASR WER 与对话评测之外的通用 LLM / 多模态评分器。
