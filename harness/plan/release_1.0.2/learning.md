# 从 MCP 工具到 CEDAR 内置助手

[返回开发计划](README.md) · [勾选学习任务](checklist.md) · [查看验收设计](implementation.md)

## 第一天

先读 20 分钟，再按[第一天练习](checklist.md)写一个可测试的诊断函数。

1. 读 [MCP Architecture overview](https://modelcontextprotocol.io/docs/learn/architecture) 的 Participants 和 Primitives，理解 Host、Client、Server 分别负责什么。用自己的话解释谁在调用模型。
2. 读 [Build an MCP server](https://modelcontextprotocol.io/docs/develop/build-server) 的 Core MCP Concepts 和 Python 工具示例，找出工具名、参数与返回值。今天先把这些字段写在纸上。
3. 对照 [CEDAR 已有测试](../../../tests/test_evaluations.py#L584) 和 [get_evaluation_report](../../../apps/api/services/evaluation/reports.py#L94)。观察 `evaluations.outputs_invalid` 与 `eval.alert.missing_prediction` 分别能证明什么。尝试删去告警，判断还能否确定缺失的是哪条样本。

## 第一层 · 外部 Agent 使用 CEDAR

### 01–02 场景与评测基线

- 视频主线：[Andrew Ng · Agentic AI](https://www.deeplearning.ai/courses/agentic-ai)。先看模块 1 的任务拆解与评测，开发时再看模块 3 的工具调用、模块 4 的错误分析和成本。评分作业标有 Pro，下面的练习不依赖付费作业。
- 必读：[Anthropic · Building effective agents](https://www.anthropic.com/research/building-effective-agents)。读前三节和 Routing，重点看哪些问题可以直接写成确定的代码。
- 中文补课：[Hugging Face 智能体课程第一单元](https://huggingface.co/learn/agents-course/zh-CN/unit1/introduction)。工具请求、观察结果、循环三者还有疑惑时再读。

**练习**　让程序根据故障码给出固定提示。再写一个需要追问才能回答的问题，例如「上次是哪次？」。把这两个样例放进基线，后面检查模型是否真的提供了额外价值。

### 03–04 从 Python 函数到远程 MCP 工具

先读[服务端调用路线](../../../apps/mcp/README.md)，再对照[测试里的 Client](../../../tests/test_mcp.py)。外部 Host 管理 Client。内置助手复用 Python 服务，只有需要连接其他 MCP Server 时才引入自己的客户端。

- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 与 [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)。先用 stdio 运行一个只读工具，比较 Python 签名、发现到的 Schema 和一次调用结果。
- 跟读[内置授权请求](../../architecture/oauth.md)和[测试](../../../tests/test_oauth_provider.py)。先看有效请求如何进入 pending，再比较未知客户端、错误回调和错误资源分别在哪里被拒绝。思考为什么拿到客户端密钥还不能读取评估数据。
- 跟读[授权页](../../../apps/web/src/features/auth/ConsentPage.tsx)和[决定事务](../../../apps/api/services/oauth/consent.py)。区分浏览器绑定、Web 会话、CSRF 和客户端 state 各自保护的对象。用并发测试确认同一次申请只能产生一个结果。
- 在[兑换测试](../../../tests/test_oauth_tokens.py)中跟踪 `code → R1 → R2`。比较授权码复用和刷新令牌复用的结果，解释为什么检测到刷新重放时要先提交撤销，再向客户端返回错误。
- 先在[管理页](../../../apps/web/src/features/auth/GrantsPage.tsx)撤销一份授权，再比较[授权撤销](../../../tests/test_oauth_grants.py)和[目录撤权](../../../tests/test_evaluations.py)的结果。前者在 HTTP 入口拒绝身份，后者在工具层限制数据。
- [传输协议](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 与 [授权规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)。重点看 Streamable HTTP、Origin、授权服务发现与令牌受众。接入时核对实际 SDK 和客户端协商的协议版本。

- [OpenAI 接入自定义 MCP Server](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)。确认工作区权限、测试地址和认证方式，再创建私有连接。

**练习**　用同一执行 ID 分别调用本地函数、Inspector 和[自选 MCP Host](remote-mcp.md)（例如 ChatGPT）。对比三份结果里的样本键和错误码。切换到无权账号，再观察服务端在哪一步拒绝请求。

## 第二层 · 自己构建 Agent

### 05–06 谁决定下一步，谁执行？（约 60 分钟）

- [OpenAI · Function calling](https://developers.openai.com/api/docs/guides/function-calling)。看工具调用流程、参数约束和如何把返回值关联到请求。
- [OpenAI Agents SDK 中文文档 · 智能体运行](https://openai.github.io/openai-agents-python/zh/running_agents/)。重点读「智能体循环」。先写最小循环，再对照 Runner 负责了哪些事。

**练习**　脚本模型第一次要求查看某次执行，第二次根据告警返回答案。补三条测试：工具不存在、参数缺失、重复索要同一证据。确保程序有界退出，并打印脱敏的动作和结果，无需记录模型内部思考。

### 07 模型该看到多少数据？（约 75 分钟）

- [Anthropic · Writing effective tools](https://www.anthropic.com/engineering/writing-tools-for-agents)。关注工具命名、返回字段、错误提示和如何拿真实任务验证工具。
- [Anthropic · Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)。关注按需获取信息、历史压缩与长任务笔记。

**练习**　合成一千条预测，只让模型看到总数、缺失数、十条以内的异常键和受控引用。比较完整输入与摘要输入的 token、耗时和事实正确率。检查是否还能准确追溯原 Attempt，且没有签名链接外泄。

## 第三层 · 可靠执行与评测

### 08 怎样让一次授权只执行一次？（约 75 分钟）

- [LangGraph · Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)。看暂停、恢复以及节点重放对副作用的影响。无需先引入框架。
- [AWS Builders’ Library · Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)。重点读调用方请求标识、迟到的请求和同一标识下意图改变的问题。

**练习**　在本地模拟事务提交成功后响应丢失。两个并发请求使用同一确认单，最终只能看到一个新 Attempt、一条提交任务和相同的回执。再验证撤权、拒绝、过期都不能排队。

### 09 如何证明修改有效？（约 90 分钟）

- [Anthropic · Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)。先看任务、轨迹、环境结果与评分器，再看能力评测、回归和多次尝试。
- 回看 [Agentic AI](https://www.deeplearning.ai/courses/agentic-ai) 模块 4。先把失败归因到选错对象、缺证据、越权或执行错误，再决定改代码、提示词还是工具。

**练习**　固定模型和数据，只改变工具返回结构，按[验收用例](implementation.md#发布前怎样验收)比较两版。至少保留一个「回答声称成功，但数据库没有新执行」的反例。将结果正确、过程合规、成本和延迟分别报告。

### 10 怎样定位一次慢请求？

对照[验证指南](../../workflows/verification.md)，选一次诊断，按请求 ID 串起模型调用、工具查询和证据校验，找出耗时最长的一步。再关闭助手，验证原有评估页面和 CLI。记录验证环境与失败原因。

## 选修

- [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) 可用于对照第 06 步的手写循环，比较工具权限、调用次数和停止条件。
- 结构化数据不足以解释故障时，再学习 [LangChain Retrieval](https://docs.langchain.com/oss/python/langchain/retrieval)，用关键词检索做基线，区分手册建议和本次执行的真实证据。
