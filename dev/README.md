# 本地源码开发

在一个终端运行 `./dev/start.sh` 即可启动 API 和 Web。调试后台任务时加上 `--with-jobs`。日志按服务名显示，按一次 Ctrl+C 就能停止本次启动的整组服务。如果其中一个服务进程退出，启动器也会停止其余服务。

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

修改 `workers/`、`apps/api/` 或 `packages/` 下的 Python 文件会重启后台进程。修改 `.env.local` 后需手动重启相关服务。后端脚本读取本地开发配置或终端环境变量，请使用开发环境的连接信息。正式环境使用 [Docker Compose 部署](../deploy/README.md)。

## 单独启动某个服务

需要单独看日志时，可以给同一个脚本传入 `api`、`web`、`worker` 或 `scheduler`，例如 `./dev/start.sh worker`。

## 测试与构建

```sh
uv run pytest
npm --prefix apps/web run build
```
