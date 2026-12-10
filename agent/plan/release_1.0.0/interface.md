# 标注工作台布局与语言切换

打开[三种布局预览](ui-options.html)，可以用同一条对话比较三种工作方式，也可以切换中英文。预览中的对话是用户内容。布局选择只影响工作台，三个方案共用领域模型和 API。

**首版建议**：一般标注用 B，编辑分支对话用 A。如果第一批用户主要做复核，可优先 C，并保留展开对话图的入口。

## 选哪种布局？

- **A · 画布（Canvas）**：中央大图、左侧工具和右侧属性，便于缩放、键盘选择与拖动连线。适合排查分支与端口；小屏或简单分类时画布占用空间较多。[CVAT 编辑器](https://docs.cvat.ai/docs/annotation/annotation-editor/navbar/)
- **B · 专注（Focus）**：居中显示一条样本，按阅读顺序放材料和问题，提交动作固定在底部。适合长文本、音频或少量问题。复杂关系可展开同一图组件查看。[Argilla Focus 与 Bulk](https://docs.argilla.io/latest/how_to_guides/annotate/)
- **C · 队列（Queue）**：左侧切样本、中间看内容、右侧做复核，适合批量审核和异常筛选。审核栏会压缩编辑区；普通标注员只能看到有权限的样本。[Label Studio 标注界面](https://labelstud.io/guide/labeling) · [模板配置](https://labelstud.io/guide/setup)

工作台采用独立视觉设计，导航为 Projects、Templates、Datasets、Runners、Evaluations。三种方向均须支持键盘完成表单操作、焦点返回，并提供可读出源端口和目标端口的边列表。

## 切换语言时，哪些内容会变？

例如，同一条历史告警保存 `code=evaluation.missing_predictions` 和参数 `{count:2, model_name:"Acoustic Small"}`。读者切换语言后会看到：

- 英文：“Acoustic Small is missing predictions for 2 samples.”
- 中文：“Acoustic Small 有 2 条样本缺少预测结果。”

模型名称、样本数和评估运行都保持原值。数据库保存事件事实，后端返回稳定的 `code`、有类型的参数、`severity`、`entity_ref` 和 `occurred_at`。不同用户和设备可以各自选择语言，无需重跑评估。

## 系统文案与用户内容如何区分？

默认英文（`en`），可切简体中文（`zh-CN`），用户主动选择后保存偏好。框架、组件默认标签、状态、校验提示、空态、图表标题、通知、历史告警、报告和系统模板标题均引用翻译 key。CI 检查两份语言包的 key 集合和参数占位符。

用户的项目名、方案名、模板描述、转写、标注、自定义选项和退回原因保留原文。系统提供的标签与选项才使用语言包。业务 API 与交换文件沿用英文 key，用户内容原样导入导出。

## 历史报告与外部消息怎么处理？

- **网页**：即时重绘报告和告警中心，同时保留筛选、草稿、图位置和当前样本。缓存存原始数值、UTC 时间和代码，前端按 locale 格式化日期、数字与复数。[i18next 复数规则](https://www.i18next.com/translation-function/plurals)
- **下载文件**：静态报告标明生成时的 locale。选择另一种语言时，从原始结果重新导出。同一 run、同一时点的指标值保持一致。
- **外部消息**：记录发送时的 locale，并附可切换语言的线上详情。遇到未知错误代码，显示可翻译的通用提示与稳定诊断码；第三方原始日志放入详情。
