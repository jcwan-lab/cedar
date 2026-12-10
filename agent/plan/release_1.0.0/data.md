# 模板、回归与数据版本

## 模板是数据类型

对外优先使用 template_id 表示类型。如果 API 暴露 data_type，则它是同一个 template_id 的只读别名；查询按模板 ID 过滤。库中只存一个事实。template_version_id 标识精确的字段、约束和渲染协议。名称可重命名、可同名，均不能作为类型判断依据。

Template 保存稳定 ID、系统或用户归属。TemplateVersion 保存 version、renderer_key、input_schema、annotation_schema、ui_schema、schema_digest、component_registry_version。草稿可修改，发布版本冻结。有数据的项目通过新批次使用升级后的模板，旧批次仍引用原版本。内置 Dialogue 是一个预置 Template，具有固定 ID 和图编辑器 renderer_key；用户自建模板使用相同的项目、回归与版本 API。

## 低代码配置

模板作者在左侧选择 Text、Audio、Choice、Transcript、Group 等注册组件，中间排版，右侧设置字段 key、标签、必填、选项、媒体绑定与显隐条件。实例预览用合成数据，支持观察空值与校验消息。发布前校验重复 key、未注册组件、无效字段引用、循环显隐依赖、前后端 schema 方言一致性。值域与布局分开，动态表达式只使用已注册运算符。用户标签默认保留原文，可选自行提供翻译。首版内置图模板发布为系统版本，由固定编辑器处理图结构；自定义模板作者可在自己的表单上配置字段。

## 从单条修订回归

| 对象 | 关键字段与约束 |
| --- | --- |
| SourceItem | workspace_id、batch_id、stable_sample_key、template_version_id、input_artifact_digest |
| AnnotationRevision | id、source_item_id、template_version_id、payload、previous_revision_id、author；提交后不可变 |
| AcceptedItem | source_item_id、accepted_revision_id、通过的最终步骤事件。存在该记录才符合回归资格 |
| Dataset | id、workspace_id、template_id、name |
| DatasetMember | dataset_id、source_item_id、accepted_revision_id；同一来源在同一集合只有一个当前成员 |
| DatasetVersion | id、dataset_id、purpose=train 或 test、成员清单摘要、模板版本集合、父版本、发布者、发布时间 |
| VersionMember | version_id、source_item_id、accepted_revision_id、input_artifact_digest；精确引用内容与版本 |
| ExportRecord | 训练版本、使用者、方案快照、变换和导出器版本、manifest_digest、产物引用、创建与完成时间、状态 |

回归请求携带 dataset_id、明确的 accepted_revision_ids 和幂等键。事务中核对权限、来源、终审和 template_id。跨模板或失效修订返回逐条原因，默认整批拒绝，不产生部分写入。相同来源相同修订重复请求返回原结果。较新合格修订更新草稿成员，老请求不可让成员倒退。重新打开终审应产生新一轮审核，历史发布版本保持可读。

**首版版本策略。** Dataset 以模板 ID 作为归属边界。一次发布的版本默认要求相同 template_version_id；同模板跨修订的内容可分别生成版本，或经有记录的迁移统一到一个目标版本。迁移记录源、目标、转换器和结果，失败项可定位。兼容规则由显式版本约束表达。导出和评估一律解析冻结清单，禁止从当前可变成员临时重建历史数据。

**训练与测试划分。** 同一集合允许按显式选择的成员分别发布 train/test 版本；保存选择条件、最终成员和可选划分种子。对同一拆分批次按 stable_sample_key 检查交集并拒绝重叠，图的所有节点随整条对话归属一个拆分。对不同拆分/来源的潜在泄漏显示交集提示，近重复检测可后续添加。

## 训练导出实例

导出者选定 train-v3，保存方案名称 “Whisper small fine-tune”、可选配置文件引用或备注，以及实际采用的 JSONL 导出格式、字段映射、清洗与导出器版本。登记方案以用户实际填写为准，允许标记“尚未指定”，保留后续追加记录。后台生成文件、按摘要校验并完成清单后才标记 ready。重复请求复用原作业，失败可重试。登记代表数据交付和预期用途，不能推断训练发生、成功或采用了某个超参数。用户在自己的框架训练，平台无需训练队列或训练容器。
