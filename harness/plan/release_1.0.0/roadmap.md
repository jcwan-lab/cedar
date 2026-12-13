# CEDAR 1.0.0 阶段性开发清单与验收清单

**当前进度**：已完成 **CEDAR 1.0.0 全部 6 个开发阶段（Phase 0 至 Phase 6）**，涵盖工程底座、账号权限与模板发布（A1/T1）、并发租约标注流转（W1–W6/D0）、Dialogue 对话图无损往返（G1–G5）、本地类 S3 存储与目录继承授权及反映射导出（A2/D1–D5）、Argo Workflows 原生评估与 WebSocket 实时 DAG 流水线（E1–E5/A3）、以及双语闭环/跨工作区安全隔离/端到端总演练（L1–L3/P1/E2E）。

**开发节奏约定**：每个切片按「**Contracts → API (+ Worker) → CLI / Web → 完整验证**」推进；不强制所有功能三端 1:1 镜像，但**凡是本切片标记涉及的端，全部跑通验收项并留存验证命令后才算完成**。

---

## 总览路线图

| 阶段 | 里程碑 | 对应验收编号 | 涉及端 | 当前状态 |
| --- | --- | --- | --- | --- |
| **Phase 0** | 工程底座、三端架构与持久化 | M0 | API / Web / CLI / DB | ✅ 已完成并验收 |
| **Phase 1** | 账号权限、模板发布与批次 | A1 · T1 | Contracts / API / Web / CLI | ✅ 核心闭环已验收（待补一次性邀请凭据与人工浏览器巡检） |
| **Phase 2** | 标注流转、并发租约与审核退回 | W1–W6 · D0 | API / Web / CLI | ✅ 已完成并验收 |
| **Phase 3** | Dialogue 对话图编辑器与无损往返 | G1–G6 | Contracts / API / Web / CLI | ✅ G1–G5 与可视化编辑器已完成验收（大图性能基准 G6 待后续压测补录） |
| **Phase 4** | 公共草稿、数据集回归、目录授权与导出 | D0–D5 · A2 | Contracts / API / Web / CLI | ✅ 已完成并验收 |
| **Phase 5** | Argo Workflows 原生评估与溯源 | E1–E5 · A3 | Contracts / API / Worker / Web / CLI | ✅ 已完成并验收 |
| **Phase 6** | 双语闭环、安全隔离与端到端总演练 | L1–L3 · P1 · E2E | 全端 | ✅ 已完成并验收 |

---

## Phase 0 · 工程底座与三端架构（M0）

### 开发清单
- [x] Python `.venv`（CPython 3.12）与本地 PostgreSQL 16（`cedar` / `cedar_test`）
- [x] `apps/api` 分层目录（`core/settings.py`、`enums/`、`db/`、`schemas/`、`services/`、`routers/router.py` 分域分发）
- [x] `apps/cli` 零第三方依赖分层（`client.py`、`config.py`、`commands/`）与 `zipapp` 单文件打包（`cedar-cli.pyz`）
- [x] `apps/web` 方案 9A 配色体系与 `core/enums/`、`core/types/` 严格类型结构
- [x] `deploy/api.Dockerfile` 与 `deploy/web.Dockerfile` 打包对齐
- [x] 本机安装 Node.js 并验证 `apps/web` 的 `npm ci && npm run build`

### 验收清单
- [x] `alembic upgrade head` 与 `downgrade` 在真实 PostgreSQL 上往返无错
- [x] `tests/test_enum_sync.py` 通过（后端 `StrEnum` 与前端 TS 枚举零漂移）
- [x] `cedar-cli.pyz` 在仓库外独立目录可执行 `--help`
- [x] `tests/test_agent_links.py` 全部文档链接校验通过
- [x] `apps/web` TypeScript 严格检查与 Vite 生产构建零错误

---

## Phase 1 · 账号权限、模板发布与批次（M1：A1 + T1）

### 1.1 A1：账号、工作区与访问控制（API → CLI → Web）
- [x] **API**：首位平台管理员 `bootstrap`、Argon2id 密码、登录限速、Web Cookie + CSRF、CLI Bearer、会话撤销、停用/改密全量撤权、模块开关 401/403/404
- [x] **CLI**：`cedar login` / `whoami` / `workspace list` / `workspace use` / `logout`
- [x] **Web**：双语登录页、工作区切换、按服务端 `modules` 动态渲染模块卡片、退出登录
- [ ] **补齐项**：一次性限时邀请/重置凭据（数据库仅存摘要）与本地 Web 浏览器联调验证

**A1 验收清单**：
- [x] 未登录 401、缺模块 403、非成员工作区 404；平台管理员未加入工作区时无法访问其业务模块
- [x] Web 修改请求缺少或错误 `X-CSRF-Token` 返回 403
- [x] 停用账号或重置密码后，Web Cookie 与 CLI Bearer 立即失效，且无法停用最后一位有效平台管理员
- [ ] 浏览器实际完成登录 → 切工作区 → 退出 → 停用后强制重登闭环

### 1.2 T1：模板发布与批次契约（Contracts → API → Web → CLI）
- [x] **Contracts**：在 `packages/contracts/templates.py` 定义模板发布前检查、确定性字段路径校验与内置 Dialogue 模板定义
- [x] **API**：模板 CRUD、发布冻结版本（v1/v2）、同名独立、内置 Dialogue 模板通过固定 `template_id` 注册、批次创建绑定冻结模板版本
- [x] **Web**：模板管理与同路径样本校验预览页（`features/templates/TemplatesView.tsx` + `core/validation/templateValidator.ts`）
- [x] **CLI**：`cedar template list/validate/publish`

**T1 验收清单**：
- [x] 同名模板保持独立；编辑 v2 不影响已绑定 v1 的项目与批次（已发布 v1 不可修改，草稿不能建批次）
- [x] 给 Web UI（Node 实跑 `templateValidator.ts`）与 API 同一条非法样本，两者指出**完全相同且顺序一致的字段路径**
- [x] 内置 Dialogue 模板经由统一 `template_id` 机制注册并可创建批次

---

## Phase 2 · 标注流转、并发租约与审核退回（M2：W1–W6）

> **前置决策**：M2 Web 工作台开工前，按 [interface.md](interface.md) 确定默认布局（建议常规标注用 **B · Focus**，分支对话用 **A · Canvas**）。

### 开发清单
- [x] **2.1 人员组（W4 前置）**：工作区人员组 CRUD（`services/groups.py`）、项目角色绑定稳定组 ID、退组自动清理失去资格的租约/预留并保留草稿
- [x] **2.2 核心工作流与并发租约（W1–W3）**：项目/步骤/批次/样本任务状态机、PostgreSQL `FOR UPDATE SKIP LOCKED` + 个人领取槽锁防并发争抢、租约代次、幂等重放、单步/多步审核、退回重审、终审通过产生唯一 `AcceptedItem`
- [x] **2.3 队列领取与活跃工时（W5–W6）**：逐条连续打开下一条、短任务预留领取（领 5 交 2 退 3）、可控时钟工时统计（过滤纯 heartbeat、3 分钟无交互确认、双标签防重、两位处理人独立工时）
- [x] **2.4 公共草稿（D0）与 Focus 工作台**：`services/drafts.py` 跨模块共享版本化草稿；Web Focus 工作台（`features/projects/WorkbenchView.tsx`）与 CLI `cedar task claim/submit`

### 验收清单
- [x] **W1**：真实 PostgreSQL 多线程并发争抢测试通过，租约代次拒绝旧写入，重复请求幂等
- [x] **W2**：覆盖单步项目、多步审核、改派与取消全路径
- [x] **W3**：终审通过仅产生 1 条 `AcceptedItem` 回归资格记录（重放不重复）
- [x] **W4**：标注/审核分派给两组时重叠成员只计一次、禁止自审、退组撤权保留草稿与跨工作区拒绝生效
- [x] **W5**：短任务领 5 交 2 退 3 独立流转，队列不足/预留到期/退组撤权均通过
- [x] **W6**：可控时钟模拟 4 分钟关机、空闲心跳、长音频确认、双标签与接手恢复草稿，两位处理人活跃工时独立归账且旧代次拒写

---

## Phase 3 · Dialogue 对话图编辑器与无损往返（M3：G1–G6）

### 开发清单
- [x] **3.1 图契约与持久化（G1–G5）**：`packages/contracts/dialogue.py` 版本化图校验、规范摘要与精确差异比较；一对一 `graph_revisions` 表与事务导入回滚；`cedar-exchange-v1` 完整包与标准 OpenAI JSONL 双导出/再导入
- [x] **3.2 图编辑器**：`features/dialogue/DialogueGraphEditor.tsx` 可视化画布、显式端口边列表、中文 IME 组合态安全编辑与撤销栈（集成于 `WorkbenchView.tsx`）
- [x] **3.3 CLI**：`cedar dialogue validate/diff/export` 命令

### 验收清单
- [x] **G1–G3**：参考金样（[dialogue-branches.json](fixtures/dialogue-branches.json)）经提交 → DB → 导出 → 再导入，5 条边与左右端口 100% 还原；交换端口/删横向边可检出差异；损坏图整批回滚不留半张图
- [x] **G4**：金样 [dialogue-exchange/samples.jsonl](fixtures/dialogue-exchange/samples.jsonl) 导出标准 JSONL 与金样 `conversations.jsonl` 逐条一致（分支展开 2 行 + 工具调用 1 行完整保留 `tools`、`tool_calls`、`tool_call_id`）；完整包无损还原整图
- [x] **G5**：改端口生成 R2 后旧修订 R1 导出仍读旧端口，重载 R2 读新端口；提交失败保留草稿；重复提交只产生一份 `GraphRevision`
- [ ] **G6**：大图平移与中文输入性能基准待后续浏览器压测记录

---

## Phase 4 · 公共草稿、数据集回归、目录授权与导出（M4：D0–D5 + A2）

### 开发清单
- [x] **4.1 基础设施**：`apps/api/core/storage.py`（本地类 S3 文件系统对象存储 `.cedar_storage/` + HMAC-SHA256 签名下载 URL）、`apps/api/services/drafts.py`（Annotation 与 Dataset 公共草稿）、PostgreSQL Outbox 与 Taskiq 作业架构（`apps/api/workers/`）
- [x] **4.2 目录继承授权（A2）**：数据集目录树（`services/datasets/folders.py`）、新建子目录空成员、授子自动补授缺失祖先并返回 `auto_granted_ancestor_ids`、撤父同事务级联收后代、移动目录无环校验（`409 datasets.folder_cycle`）与全祖先链访问守卫
- [x] **4.3 数据回归与冻结版本（D1–D3）**：同模板幂等回归（拒绝跨模板/未终审，旧修订不倒退）、3 层内容寻址 SHA-256 哈希（`packages/contracts/datasets.py`，递归归一化单/多音频 `sha256`）、版本派生链（`parent_version_id`）与 `split_batch_id` 训练/测试交集拦截（`409 datasets.split_overlap`）
- [x] **4.4 训练导出与预标注交换（D4–D5）**：登记外部训练方案、反映射导出（`join` / `scale` / `enum_map` → JSONL / CSV 写入本地 S3 并签发限时下载 URL）、JSONL 与 CSV（显式 `split` 分隔符拆分多音频并绑定本地 S3 媒体）预标注预览/导入与领取回显
- [x] **4.5 CLI & Web**：Web 数据集目录树、建集、发布版本与反映射导出页（`features/datasets/DatasetsView.tsx`）；CLI `cedar dataset list/publish/export`

### 验收清单
- [x] **D0**：Annotation 与 Dataset 调用同一草稿函数，跨模块隔离、并发保存与提交失败回滚通过
- [x] **D1–D3**：跨模板整批拒绝、重复回归幂等、旧请求不倒退修订；更新/派生新版本后历史冻结版本 `manifest_digest` 不变；重排字段键或迁移媒体 `storage_key`（同 `sha256`）摘要不变，改 1 字符或交换多音频顺序摘要变化；训练/测试拆分检出交集
- [x] **D4–D5**：CSV `a.wav|b.wav` 经 `split + bind_media` 预标注导入（预览不写库、确认后领取回显双音频与预标注）→ 审核回归 → 冻结版本 → 反映射导出回外部 CSV，签名 URL 下载 SHA-256 与 `artifact_digest` 一致，篡改签名返回 403
- [x] **A2**：父目录撤权、兄弟目录隔离与无权下载在列表、`total`、详情、版本、导出重签与 CLI 上一致返回 404/过滤

---

## Phase 5 · Argo Workflows 原生评估与溯源（M5：E1–E5 + A3）

### 开发清单
- [x] **5.1 Runner 与模型版本**：Runner 版本化 Argo `WorkflowTemplate` Lint/发布（禁用 `:latest`，强校验 `@sha256:` 摘要与 `run_manifest_uri`/`output_prefix`）、ModelVersion 可复现校验、`core/settings.py` 新增 `ArgoSettings` 与 `core/argo.py`（支持真实 HTTP Argo Server 与本地确定性模拟器双模式）
- [x] **5.2 评估调度与 Worker 对账（E1–E3）**：前置校验（仅接受已发布 `test` 版本、模板兼容与声明式业务参数）、单事务写入不可变快照 + 冻结清单 + PostgreSQL Outbox、Taskiq 异步任务 `evaluations.submit` 确定性命名防重提交、定时任务 `reconcile_evaluations_task` 对账与取消竞争收敛
- [x] **5.3 报告、告警与实时鉴权（E4–E5 + A3）**：结构化指标与逐条预测下钻（含 `accepted_revision_id` 溯源与可比性对比）、缺失/重复/越界预测定位具体样本告警、Worker 提交前与报告/下载签发前实时校验测试集目录资格
- [x] **5.4 CLI & Web**：`cedar eval list/run/status/report` 与 Web 评估发起/报告详情页（`features/evaluations/EvaluationsView.tsx`）

### 验收清单
- [x] **E1–E2**：跑通 3 阶段 ASR `WorkflowTemplate`（`prepare -> predict -> score`，产出 WER 与逐条预测）；`train` 版本、模板不匹配、未发布 Runner 或非法业务参数均在提交前拒绝
- [x] **E3**：Worker 重启或重复触发 `submit_evaluation_attempt` 按确定性 Workflow 名查重，Argo 提交计数恒为 1；重跑保留历史 attempt
- [x] **E4–E5**：缺失预测精准产出带 `sample_key` 的结构化告警并标记失败；模型、测试集清单摘要、Runner 规范摘要、指标与产物签名下载全量可追溯，支持同基线运行对比
- [x] **A3**：排队中撤回测试集目录资格后，Worker 在提交前以 `evaluations.access_revoked` 终止且零 Argo 提交；历史报告、运行列表与重新签发下载同步返回 404/过滤

---

## Phase 6 · 双语闭环、安全隔离与端到端总演练（M6：L1–L3 + P1 + E2E）

### 开发清单
- [x] **6.1 国际化闭环（L1–L3）**：`packages/contracts/i18n.py` 双语系统词典与静态报告重导出接口（`GET /evaluations/{run_id}/report/export?locale=en|zh-CN&format=markdown|json`）、Web 报告一键导出中/英静态报告、CI 自动化检查中英文 key 与 `{placeholder}` 占位符完全一致（`tests/test_i18n_parity.py`）
- [x] **6.2 全局安全回归（P1）**：全业务接口（模板、项目、批次、数据集、版本、导出、对象存储、Runner、模型、评估报告与 WebSocket）跨工作区 ID 渗透与非成员平台管理员隔离回归（`tests/test_security_isolation.py`）
- [x] **6.3 端到端总演练**：按 [delivery.md](delivery.md#端到端演练四条客服对话) 跑通四条客服对话 + ASR 原生 Argo 复跑（`tests/test_e2e_release_1_0_0.py`）

### 验收清单
- [x] **L1–L3**：中英语言包 key 与占位符 100% 对齐；未知错误码优雅回退并保留诊断码；静态报告按 `en`/`zh-CN` 重导出时标题/状态/告警切换语言，用户项目名/数据集名/模型名/退回原因与指标数值保持完全一致
- [x] **P1**：跨工作区资源 ID、非成员平台管理员访问、存储路径穿越、篡改签名 URL 与跨工作区 WebSocket 一律拒绝（403/404）
- [x] **E2E 总演练**：四条客服对话（双批次 → 缺口端口报错定位回滚 → 修复导入 → 退回重审保留中文原因 → 拆分训练/测试版本 → 登记 `"external experiment A"` 导出 → Argo 评估 → 中英报告核对）与 `Speech Transcription` ASR 原生 Argo WER 评估全绿通过
