# CEDAR · Agent 工作指南

按当前问题选一个入口。跨模块改动，先找调用双方，再查契约和验证方法。

## 写 Markdown 时，先考虑读者

**文档写给接手这项工作的人，需要降低文档的信息密度**

- 开头先回答读者最关心的问题：现在能做什么、该选哪个方案，或在哪一步需要停下来。随后再展开理由和实现细节。
- 用能说明内容的小标题。一段讲清一件事，操作按先后顺序写，命令旁给出预期结果。
- 首次出现的项目术语用一句话解释。状态机、数据契约等复杂概念，先举一个能走通的例子，再列字段与边界情况。
- 表格用于查找和比较。如果每个单元格都需要一段解释，就按主题拆成小节。完整约束留在所属文档，入口只给路径。
- 交付前以接手者的身份读一遍：只看标题能找到问题吗？照着步骤知道做到哪里算成功吗？涉及风险时能找到谁来批准吗？

## 理解需求与设计

- 找迭代范围和验收条件 → [版本计划](harness/plan/README.md)
- 查“数据回归”等项目术语 → [业务领域](harness/domains/README.md)
- 找模块、源码入口和调用关系 → [代码地图](harness/architecture/README.md)
- 查一个字段由谁写、谁读取 → [接口与交换格式](harness/contracts/README.md)
- 查方案为什么这样选 → [架构决策](harness/decisions/README.md)

## 实现与验证

- 写代码、做评审 → [工程约定](harness/rules/engineering.md)
- 判断改动风险和人工检查点 → [RZ 分级](harness/boundaries/README.md)
- 启动本地服务、检查热重载 → [开发脚本](dev/README.md)
- 选择本地验证命令 → [验证指南](harness/workflows/verification.md)
- 寻找可复用的多步操作 → [项目技能](.agents/skills/README.md)
- 确认哪些检查会自动触发 → [自动检查](harness/hooks/README.md)

## 排障与维护

- 根据故障现象排查 → [运行手册](harness/runbooks/README.md)
- 审查代码或文档漂移、跟进技术债 → [质量巡检](harness/quality/README.md)
- 验证 Agent 是否找对资料、按指令行动 → [Agent 行为评测](harness/evals/README.md)

新增一级目录时，在这里补一条“什么时候读”的路由。
