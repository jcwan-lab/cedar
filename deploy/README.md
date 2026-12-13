# 正式环境部署

本目录提供 Docker Compose 部署配置。日常改代码请使用[本地开发脚本](../dev/README.md)。

## 使用 Docker Compose 启动

在已安装 Docker Engine 和 Compose v2 的机器上，从仓库根目录执行。标准组合包含 API、Web、Worker 和 Scheduler。Worker 消费任务，Scheduler 按计划向同一 RabbitMQ 投递。Nginx 提供构建好的前端页面，并将同源的 `/api/` 请求转发到 API。主机默认只在回环地址的 8080 端口提供入口。

1. 首次使用时创建本机配置，已有文件会保留。

   ```sh
   test -e .env || (umask 077 && cp .example_env .env)
   ```

2. 根据环境填写 `.env`。模板中的值均为空，只有后端容器接收服务连接参数。

   | 配置项 | 用途 |
   | --- | --- |
   | `CEDAR_BIND_ADDRESS`、`CEDAR_HTTP_PORT` | Web 对外监听地址、端口；默认分别为 `127.0.0.1`、`8080` |
   | `CEDAR_DATABASE_URL` | PostgreSQL 连接串，主机名需能从 API 容器访问 |
   | `CEDAR_S3_ENDPOINT_URL`、`CEDAR_S3_REGION`、`CEDAR_S3_BUCKET` | S3 兼容存储服务的地址、区域和桶名 |
   | `CEDAR_S3_ACCESS_KEY_ID`、`CEDAR_S3_SECRET_ACCESS_KEY` | 对象存储的访问凭据 |
   | `CEDAR_BROKER_URL` | 完整启动必填，使用 CEDAR 专用 RabbitMQ 虚拟主机和有声明队列、读写消息权限的账号 |
   | `CEDAR_RABBITMQ_PASSWORD` | 仅用于下述本机 RabbitMQ 组合，首次初始化账号时使用 |
   | `CEDAR_SCHEDULER_PROBE` | 设为 `1` 启用每分钟探针，留空关闭 |

   当前 API 只提供健康检查。PostgreSQL 和对象存储连接项为后续模块预留；Worker、Scheduler 启动时即使用 RabbitMQ 连接。项目的 `.gitignore` 和镜像构建上下文都排除了 `.env`。

3. 已有 RabbitMQ 时，校验配置并启动四个服务。需要本机 RabbitMQ 时，改用下一节的组合。安静模式可以避免终端打印展开后的连接串。

   ```sh
   docker compose --env-file .env config --quiet
   docker compose --env-file .env up --build --detach --wait
   docker compose ps
   ```

4. 打开 [Web 入口](http://127.0.0.1:8080)，或通过 Web 代理检查 API。自定义了监听端口时，相应修改地址。

   ```sh
   curl -fsS http://127.0.0.1:8080/api/health
   ```

   API 和 Web 应显示 healthy，Worker 和 Scheduler 应持续运行；接口应返回 `{"status":"ok"}`。需要停止本机这套服务时，在同一目录执行 `docker compose down`。

## 本机连同 RabbitMQ 一起启动

将随机十六进制密码填入 `.env` 的 `CEDAR_RABBITMQ_PASSWORD` 行（可用 `openssl rand -hex 24` 生成）。在它下方设置 `CEDAR_BROKER_URL=amqp://cedar:${CEDAR_RABBITMQ_PASSWORD}@rabbitmq:5672/`。本机组合在内部网络提供 RabbitMQ，队列数据保存在命名卷中。已初始化卷的账号密码由 RabbitMQ 管理。

```sh
docker compose -f compose.yaml -f deploy/compose.rabbitmq.yaml config --quiet
docker compose -f compose.yaml -f deploy/compose.rabbitmq.yaml up --build --detach --wait
```

要验证定时投递，在启动前将 `CEDAR_SCHEDULER_PROBE` 设为 `1`，然后查看 `docker compose logs --follow worker`。下一次分钟调度后，出现 `CEDAR scheduler probe received by worker` 表示 Scheduler、RabbitMQ 和 Worker 已连通。只需保留一个 Scheduler 实例。同一工作队列可由多个 Worker 消费。

使用完毕后，执行 `docker compose -f compose.yaml -f deploy/compose.rabbitmq.yaml down` 停止本机组合。若仅开发网页和 API，可使用 `docker compose up --build --detach --wait api web` 独立启动这两项。

## CLI 如何发布给用户？

首版由 Web 服务直接分发。Compose 构建 Web 镜像时，基于同一份仓库中的 `apps/cli/`（打包规范与本地 `apps/cli/build_bundle.py` 一致）生成零第三方依赖的单文件 Python `zipapp` 静态产物 `/downloads/cedar-cli.pyz`，随页面一起交给 Nginx。发布新版 Web 镜像即可同步更新页面和客户端，用户重新下载即可升级；本地也可运行 `python3 apps/cli/build_bundle.py cedar-cli.pyz` 独立构建。下载使用站点本身的访问地址；数据集 bucket 和对象存储凭据专用于业务数据。Vite 开发服务器也提供同一下载路径。

启动后打开 [CLI 下载与命令参考](http://127.0.0.1:8080/cli)。选择操作系统后，页面按当前站点生成命令。可在装有 Python 3.9+（推荐 3.12 或 3.13）的机器上从 Compose 默认入口验证：

```sh
curl -fsSLo cedar-cli.pyz http://127.0.0.1:8080/downloads/cedar-cli.pyz
python3 cedar-cli.pyz --version
python3 cedar-cli.pyz --help
python3 cedar-cli.pyz health --api-url http://127.0.0.1:8080
```

## 后续部署计划

Web 健康检查及后台投递可分别验证。数据持久化阶段计划接入 PostgreSQL 和对象存储；业务作业阶段再接入统一作业表与待投递事件；验证评估执行时再引入开发用 Kubernetes 集群和 Argo Workflows。[架构设计](../harness/plan/release_1.0.0/architecture.md) · [Runner 与评估](../harness/plan/release_1.0.0/evaluation.md)
