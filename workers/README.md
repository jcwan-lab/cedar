# Worker 与 Scheduler

[运行入口](runtime.py)使用 Taskiq 和 RabbitMQ。Compose 分别启动一个消费进程服务和一个定时调度服务，共用锁定的后端依赖。Scheduler 每个部署运行一份，两类进程使用同一专用 RabbitMQ 虚拟主机。

本地调试时，运行 `./dev/start.sh --with-jobs` 一起启动 API、Web、Worker 和 Scheduler，修改 Python 源码后会自动重载。[开发环境配置](../dev/README.md)

## 如何验证投递？

在部署环境的 `.env` 中设置 `CEDAR_BROKER_URL`。需要检查整条链路时开启 `CEDAR_SCHEDULER_PROBE=1` 并重新创建 Scheduler。Scheduler 按分钟发送诊断任务，由 Worker 执行并写入日志。探针默认关闭。[启动命令与预期输出](../deploy/README.md)

业务作业将由投递器读取 PostgreSQL 待投递事件，再交给 Worker 生成导出、提交评估或收集结果。统一作业表、评估对账与 Argo 提交仍在首版计划中。[后台作业选型](../harness/decisions/0001-background-jobs.md) · [评估设计](../harness/plan/release_1.0.0/evaluation.md)
