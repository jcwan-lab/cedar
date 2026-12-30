# 从功能找到代码

Web 和 CLI 都通过 HTTP 调用 API；后端采用分层清晰的模块化单体，Worker 与 API 共享 `db/` 和 `services/`。

## 仓库入口索引

| 要查什么 | 从哪里开始 |
| --- | --- |
| API 应用装配、分模块配置、存储、Argo 与总路由 | [main.py](../../apps/api/main.py) · [core/settings.py](../../apps/api/core/settings.py) · [core/storage.py](../../apps/api/core/storage.py) · [core/argo.py](../../apps/api/core/argo.py) · [routers/router.py](../../apps/api/routers/router.py) |
| 后端管理与数据迁移命令 | [cmd/__main__.py](../../apps/api/cmd/__main__.py) · [cmd/bootstrap.py](../../apps/api/cmd/bootstrap.py) · [cmd/db.py](../../apps/api/cmd/db.py) |
| 数据库模型、序列化与迁移 | [任务表与迁移](runner.md#迁移与回退) · [db/models/](../../apps/api/db/models/__init__.py) · [db/serialization.py](../../apps/api/db/serialization.py) · [alembic.ini](../../alembic.ini) |
| 异步作业与周期任务（Taskiq） | [services/jobs/](../../apps/api/services/jobs/__init__.py) · [workers/broker.py](../../apps/api/workers/broker.py) · [workers/async_tasks/](../../apps/api/workers/async_tasks/__init__.py) · [workers/scheduled/](../../apps/api/workers/scheduled/__init__.py) · [workers/runtime.py](../../apps/api/workers/runtime.py) |
| 枚举与 HTTP Pydantic 契约 | [enums/](../../apps/api/enums/__init__.py) · [schemas/access.py](../../apps/api/schemas/access.py) |
| 业务逻辑与事务 | [services/access.py](../../apps/api/services/access.py) · [services/templates.py](../../apps/api/services/templates.py) · [services/workflow/](../../apps/api/services/workflow/__init__.py) · [services/dialogue.py](../../apps/api/services/dialogue.py) · [services/datasets/](../../apps/api/services/datasets/__init__.py) · [services/evaluation/](../../apps/api/services/evaluation/__init__.py) · [services/jobs/](../../apps/api/services/jobs/__init__.py) |
| HTTP 路由控制器（分域子目录） | [routers/system/](../../apps/api/routers/system/__init__.py) · [routers/access/](../../apps/api/routers/access/__init__.py) · [routers/templates/](../../apps/api/routers/templates/__init__.py) · [routers/projects/](../../apps/api/routers/projects/__init__.py) · [routers/dialogue/](../../apps/api/routers/dialogue/__init__.py) · [routers/datasets/](../../apps/api/routers/datasets/__init__.py) · [routers/evaluations/](../../apps/api/routers/evaluations/__init__.py) · [routers/storage/](../../apps/api/routers/storage/__init__.py) · [routers/jobs/](../../apps/api/routers/jobs/__init__.py) |
| 浏览器前端结构与 TS 枚举/类型 | [app/App.tsx](../../apps/web/src/app/App.tsx) · [core/enums/](../../apps/web/src/core/enums/index.ts) · [core/types/](../../apps/web/src/core/types/access.ts) · [vite.config.ts](../../apps/web/vite.config.ts) |
| 命令行入口与子命令 | [cli/__main__.py](../../apps/cli/__main__.py) · [cli/client.py](../../apps/cli/client.py) · [CLI 说明](../../apps/cli/README.md) |
| 工作区成员、人员组与批次权限 | [步骤分配、数据集验收与升级](step-assignments.md) |
| Runner、任务类型与多次执行 | [Runner 与任务类型](runner.md) |
| OAuth 客户端预注册、授权流程与迁移 | [从一次授权理解五张表](oauth.md) |
| MCP 工具发现、会话认证与调用 | [MCP 架构与调用流程](mcp.md) · [运行说明](../../apps/mcp/README.md) · [server.py](../../apps/mcp/server.py) · [评估诊断](../../apps/api/services/agent_tools/inspect_attempt.py) |
| 跨进程共享数据格式 | [packages/contracts](../../packages/contracts/README.md) |

## 应用目录结构与依赖边界

### 1. `apps/api`（后端分层架构）

```text
apps/api/
├── main.py          # FastAPI create_app() 工厂、lifespan 全局装配与异常处理
├── cmd/             # 生产与开发共用的管理/迁移命令（python -m apps.api.cmd）
├── core/            # settings（分模块配置）、logging、middleware、errors、security、deps
├── enums/           # 按业务域拆分的 StrEnum 枚举目录（access.py、templates.py、...）
├── db/              # base、session、serialization（ORM<->Schema/分页）、migrations/、models/
├── schemas/         # 按业务域拆分的 Pydantic HTTP 契约
├── services/        # 按业务域拆分的业务逻辑与写事务（含 jobs/ Outbox 状态机，Worker 复用此层）
└── routers/         # router.py 总分发 + 按业务域分目录（system/、access/、...）
```

**依赖方向**：`routers` → `services` → `db/models` + `db/serialization`。`routers` 禁止直接操作 ORM 对象；新业务路由必须显式声明 `core/deps.py` 的访问策略。

### 2. `apps/web`（前端特性模块化）

```text
apps/web/src/
├── main.tsx         # 挂载入口与全局样式引入
├── app/             # 应用壳（顶栏、工作区切换、按服务端模块动态渲染的导航）
├── core/            # enums/（按域拆分的枚举）、types/（API 接口类型）、api/（Cookie+CSRF）、i18n/、styles/
├── components/      # 无业务的通用 UI 原语
└── features/        # 按业务域拆分（auth、cli、templates、projects、dialogue、datasets、evaluations）
```

**依赖方向**：`features/*` 只能依赖 `components/` 和 `core/`，不横向耦合；菜单与错误码由服务端事实驱动。

### 3. `apps/cli`（零依赖分层客户端）

```text
apps/cli/
├── __main__.py      # argparse 子命令注册与分发
├── client.py        # 纯标准库 urllib HTTP 客户端
├── config.py        # 本地 session.json 读写（0o600 权限）
└── commands/        # 按业务域拆分的子命令（health、auth、workspace、...）
```

**约束**：仅使用 Python 标准库；成功结果向 `stdout` 输出结构化 JSON，错误走 `stderr` 并返回非 0 退出码；部署站点通过 `zipapp` 将整个 `apps/cli/` 打包为单文件 `cedar-cli.pyz` 分发。

### 4. `apps/mcp`（stdio 和本机 Streamable HTTP）

Host 管理客户端，可启动 `python -m apps.mcp` 子进程，或直连 FastAPI 按需挂载的 `/mcp`。服务端通过 `apps/api/services` 复用会话认证、业务权限和评估查询。API 服务层不依赖 MCP。模型、对话和工具选择由用户本机的 Host 管理。

---

**后台执行与部署**：[Worker 说明](../../apps/api/workers/README.md) · [部署说明](../../deploy/README.md) · [版本计划](../plan/README.md)
