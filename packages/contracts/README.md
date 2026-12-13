# 共享数据契约

跨进程与前后端共享的纯确定性契约与校验逻辑统一维护在本目录，由 `apps/api`、Worker 与测试共同复用（HTTP 接口契约由 API 的 Pydantic 模型定义并通过 `/openapi.json` 发布）：

| 模块 | 职责 |
| --- | --- |
| [templates.py](templates.py) | 模板控件注册表、可见性成环检测、确定性样本字段校验与 `schema_digest`、内置 Dialogue 模板定义 |
| [dialogue.py](dialogue.py) | 多轮分支对话图校验、规范化摘要、`diff`、完整包与 OpenAI JSONL 双向转换（样例见[分支与汇合样例](../../harness/plan/release_1.0.0/fixtures/dialogue-branches.json)） |
| [datasets.py](datasets.py) | 3 层内容寻址 SHA-256 哈希（`cedar-sample-v1` / `cedar-manifest-v1`）、CSV/JSONL 预标注正向映射与训练集反映射 |
| [evaluation.py](evaluation.py) | Argo `WorkflowTemplate` Lint 校验、确定性 Workflow 命名、输出清单与逐条预测校验 |
| [i18n.py](i18n.py) | 评估告警与双语静态报告（EN / zh-CN）系统词典 |
