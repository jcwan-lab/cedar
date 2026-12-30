# 本地源码开发

在一个终端运行 `./dev/start.sh` 即可启动 API 和 Web。调试后台任务时加上 `--with-jobs`。日志按服务名显示，按一次 Ctrl+C 就能停止本次启动的整组服务。如果其中一个服务进程退出，启动器也会停止其余服务。

## 本机使用 Navigator

先按下文准备依赖并将隔离开发库升级到当前版本。当前源码默认显示 Navigator，若要关闭可设置 `CEDAR_NAVIGATOR_ENABLED=false`。从旧版配置复制过该变量时，请删除显式的 `false` 或改为 `true`。在仓库根目录的 `.env.local` 配置 `GEMINI_API_KEY` 后运行 `./dev/start.sh`，即可在本机体验自然语言对话。助手写入需单独开启 `CEDAR_NAVIGATOR_WRITES_ENABLED=true`，每次仍要预览、人工确认。

[本机入口](navigator_api.py)仅对回环地址或本机 Unix socket 数据库提供聊天策略。发送问题会调用 Gemini 3.5 Flash-Lite，包括为计数、规划和摘要发送问题、获准的近期问题、页面类型、工具契约、结构化结果和偏好。请勿输入私密信息。常见凭据和邮箱会被拦截，筛查无法识别全部敏感内容。旧离线问题、表单、快捷操作文本和工具展示原文不随历史重发。

未指定额度时，工作区与全局分别按 UTC 日限 100,000 微美元（各 0.10 美元，取更严格的限制）。可用 `CEDAR_NAVIGATOR_WORKSPACE_DAILY_MICROS`、`CEDAR_NAVIGATOR_PLATFORM_DAILY_MICROS` 调整。任一额度为 0、缺少密钥或设置 `CEDAR_NAVIGATOR_ALLOW_MODEL=false` 均只保留快捷操作。其他部署入口不会加载本机策略。

标准 API 与 Compose 不会自动加载回环开发配置。审核与逐条同意见[候选版外发边界](../harness/plan/release_1.0.3/rc-acceptance.md#标准-api-如何控制外发)。

## 首次准备

安装 Python 3.12、uv、Node.js 22.12+ 和 npm。在仓库根目录执行以下命令，之后只有依赖变化时才需要重新安装。

```sh
uv sync --locked
npm --prefix apps/web ci
```

## 启动 API 和 Web

在仓库根目录执行。

```sh
./dev/start.sh
```

打开 [本地页面](http://127.0.0.1:5173)。Vite 会实时更新页面，并把 `/api` 请求转给 8000 端口的 Uvicorn。保存 API 的 Python 源码后，Uvicorn 自动重启应用。当前健康检查可独立运行，无需数据库或队列配置。

访问 [经 Web 代理的健康检查](http://127.0.0.1:5173/api/health) 应看到 `{"status":"ok"}`。接口调试入口是 [Swagger UI](http://127.0.0.1:8000/docs)。要从命令行检查，可执行 `uv run python -m apps.cli health`。

## 调试 Worker 和 Scheduler

准备一个本机可达的开发 RabbitMQ。若已在本机安装 RabbitMQ，可在独立终端运行 `rabbitmq-server`。将仓库根目录的 `.example_env` 复制为 `.env.local`，填入以下配置。示例适用于本机默认 RabbitMQ 账号和虚拟主机。使用共享开发实例时，请换成自己的开发凭据和专用虚拟主机。

```dotenv
CEDAR_BROKER_URL=amqp://guest:guest@127.0.0.1:5672/
CEDAR_SCHEDULER_PROBE=1
```

如果已经启动了 API 和 Web，先按 Ctrl+C 停止，再用下面的命令同时启动 API、Web、Worker 和 Scheduler。

```sh
./dev/start.sh --with-jobs
```

同一开发队列运行一个 Scheduler。开启探针后，每分钟会投递一次任务，Worker 日志出现 `CEDAR scheduler probe received by worker` 表示链路跑通。日常开发可将探针留空。

修改 `apps/api/` 或 `packages/` 下的 Python 文件会重启后台进程。修改 `.env.local` 后需手动重启相关服务。后端脚本读取本地开发配置或终端环境变量，请使用开发环境的连接信息。正式环境使用 [Docker Compose 部署](../deploy/README.md)。

## 单独启动某个服务

需要单独看日志时，可以给同一个脚本传入 `api`、`web`、`worker` 或 `scheduler`，例如 `./dev/start.sh worker`。

## 测试与构建

运行后端测试前，先执行 `uv sync --locked` 并安装本机 PostgreSQL 服务端工具。已验证 PostgreSQL 16，无需手动启动数据库。使用普通用户运行，直接执行脚本即可。

```sh
./dev/test.sh
```

脚本在私有临时目录创建 PostgreSQL 实例，仅通过 Unix 套接字访问。脚本对主测试库执行 Alembic 迁移与模型一致性检查，再复制空库用于双库隔离验证。两个库都随临时实例清理。测试数据由各用例创建。脚本忽略继承的 `CEDAR_*` 和 PostgreSQL 连接设置，不读取 `.env.local`。

部分测试会清空数据表。日常回归优先使用该脚本，避免直接对开发库执行 pytest。

### 只运行部分测试

```sh
./dev/test.sh tests/test_evaluations.py -k test_e4
./dev/test.sh tests/test_mcp_database_isolation.py tests/test_versions.py
```

第二条命令验证双库隔离和版本一致性，预期 5 项通过。直接运行 pytest 时，缺少第二个隔离库地址 `CEDAR_TEST_OTHER_DATABASE_URL` 会跳过双库用例。

参数原样传给 pytest。测试结束后查看终端摘要和清理提示。通过时退出码为 0，失败时保留 pytest 退出码。按 Ctrl+C 也会尝试停止和清理本次实例。若无法确认数据库已停止，脚本保留目录并报错，请先核对该实例状态。

### 找不到 PostgreSQL 工具

脚本优先检查 Homebrew 的 PostgreSQL 16，再检查 `pg_config` 和 PATH。也可以用 `PG_BIN` 指定包含 `postgres`、`initdb`、`pg_ctl` 和 `createdb` 的目录。

```sh
PG_BIN=/opt/homebrew/opt/postgresql@16/bin ./dev/test.sh
```

### 构建 Web

```sh
npm --prefix apps/web run build
```
