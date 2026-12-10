# 界面方向与中英文契约

先看[三种布局对比](ui-options.html)。这是可本地打开的静态设计稿，展示同一条对话的三种操作重心。顶部可切语言，示例对话为用户内容。选择影响工作台布局，领域模型与 API 共用。

| 选择 | 布局与手感 | 适用场景与代价 |
| --- | --- | --- |
| A · Canvas / 画布 | 大画布、独立端口、左侧紧凑工具、右侧属性。适合缩放、键盘选择、拖连线。思路参考 CVAT 的中央编辑区与专用工具栏。 | 主任务是维护分支、连边、排查对话路径。小屏和纯分类任务空间利用率较低。 |
| B · Focus / 专注 | 居中单样本、材料与问题顺序排列、底部固定提交动作。参考 Argilla 的 Focus view。 | 长文本、音频和少量问题逐条做得快。复杂关系使用同一图组件的展开视图。 |
| C · Queue / 队列 | 左侧样本队列，中间内容，右侧复核结果。借鉴 Label Studio 的数据管理与模板配置思想。 | 批量审核、异常筛选、管理员复核。普通标注员仅能看到有权限的样本，审核栏和队列会占据编辑面积。 |

官方界面与场景说明可直接比较：[CVAT 编辑器](https://docs.cvat.ai/docs/annotation/annotation-editor/navbar/) · [Argilla Focus 与 Bulk](https://docs.argilla.io/latest/how_to_guides/annotate/) · [Label Studio 标注界面](https://labelstud.io/guide/labeling) · [Label Studio 模板配置](https://labelstud.io/guide/setup)

建议首版用 B 承载通用模板、A 承载固定对话编辑器。若复核人员是首要用户，先做 C，右侧保留一键打开图视图。页面外观独立设计，系统导航用 Projects、Templates、Datasets、Runners、Evaluations。所有方向都要提供可用键盘完成的表单操作、焦点返回以及能读出源/目标端口的边列表。

## 语言切换是渲染规则

- 英文为默认，提供 en 与 zh-CN，用户主动选择后保存偏好。应用框架、组件默认标签、状态、校验提示、空态、图表标题、通知、历史报警、评估报告及系统模板标题均引用翻译 key。两种语言在 CI 比较 key 集合和参数占位符。
- 后端返回稳定 code、typed params、severity、entity_ref、occurred_at。数据库保存事件事实。不同设备和用户可以用不同语言打开同一条告警，切换语言不需重跑任务。数据缓存保存原始数值、UTC 时间和代码，前端按 locale 渲染数字、日期和复数。[i18next 复数规则](https://www.i18next.com/translation-function/plurals)
- 稳定事件示例：code=evaluation.missing_predictions，params={count:2, model_name:"Acoustic Small"}。英文显示 “Acoustic Small is missing predictions for 2 samples.”，中文显示“Acoustic Small 有 2 条样本缺少预测结果。”模型名始终原样。未知代码以可翻译的通用消息和稳定诊断码兜底，原始第三方日志作为原文详情展示。
- 用户填写的项目名、方案名、模板描述、转写、标注、自定义选项和退回原因保留原文。系统提供的选项和标签才使用语言包。业务 API 和交换文件使用英文 key，用户数据原样导入导出。
- 打开的网页报告和告警中心即时重绘，筛选目标、草稿、图位置与当前样本保持不动。已下载静态文件带生成时 locale；再次选择语言可基于原始结果重新导出。同一 run 和同一时间点的数值不随翻译变化。推送到外部的消息记录发送时 locale，并提供可随时切换语言的线上详情。
