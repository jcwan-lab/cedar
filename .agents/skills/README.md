# CEDAR 项目技能

每个技能放在自己的子目录中，入口为 `<技能名>/SKILL.md`。Agent 通过文件开头的 `name` 和 `description` 发现技能并判断何时使用，配套脚本和示例与该技能放在一起。

## 可用技能列表

| 技能 | 路径 | 用途 |
| --- | --- | --- |
| `seed-demo-data` | [.agents/skills/seed-demo-data/SKILL.md](seed-demo-data/SKILL.md) | 克隆仓库并本地启动服务后，幂等初始化全模块可浏览演示数据（2 个标注项目、模板、数据集与血缘、分流 Argo Runner、模型与评估报告） |
