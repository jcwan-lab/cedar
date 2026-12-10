# 质量巡检与已知问题

要做一次巡检，从[操作规程](audit.md)开始。要跟进上次留下的问题，看[质量债务记录](debt.md)。判断依据在[黄金原则](principles.md)。

**目前有什么证据？** [API 测试](../../tests/test_health.py)覆盖健康响应，[路由测试](../../tests/test_agent_links.py)覆盖文档链接和目录入口。其他功能的完成条件见[版本计划](../plan/README.md)；实际运行并留下证据后，再标记完成。
