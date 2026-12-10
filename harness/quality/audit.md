# 怎样做一次质量巡检

每周一北京时间 **09:17**（UTC 01:17），定时工作流读取仓库并运行机械检查。也可手动触发。计划任务运行在启用了 Actions 且支持定时任务的 GitHub 默认分支上。[工作流配置](../../.github/workflows/quality-audit.yml) · [GitHub 触发条件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## 1. 先看自动检查

在仓库根目录可以复跑同一组测试：

```sh
uv run --locked pytest -v tests/test_agent_links.py tests/test_health.py tests/test_health_contract.py
```

CI 摘要记录结果，日志保留用例、断言和失败位置。依赖安装失败或测试未执行时，记为“未验证”。

## 2. 抽查一条真实路径

这一步由维护者或手动执行本规程的 Agent 完成。先看上次巡检的提交和未结项，优先检查后来改过的接口。首次巡检可任选一个真实入口。

从说明走到实现，再追到调用方和测试，按 [GP-01 至 GP-03](principles.md)检查动态字段、重复判断和文档漂移。遇到两段相似代码，记下合并后是否会改变任一调用方的行为。

## 3. 留下能复查的记录

报告写明日期、提交或工作树状态、检查范围、证据以及结论。机械检查标为“通过／发现偏差／未验证”，语义抽查另记“已复核／待复核”。

同一原则、位置和根因的发现更新已有条目。超出本轮范围的缺口进入[债务记录](debt.md)。

## 4. 修复并复查

一次处理一个根因。先用最小反例暴露问题，再修复、复跑，关联变更和结果后关闭条目。RZ-2 合并前审查；RZ-3 改写保护逻辑或实际操作前确认。[风险分级](../boundaries/README.md)

下一轮先看未结项和已关闭问题的回归用例。相同问题反复出现时，再补能提前发现它的检查。
