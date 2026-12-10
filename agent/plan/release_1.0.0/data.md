# 从标注修订到数据集版本

假设一条转写修改了两次，第二次通过终审。数据负责人可以把这份修订归入同模板的数据集，这个动作叫**回归**。发布版本时，平台冻结每条样本及其修订。以后再修改转写，之前导出的训练集和用来评估的测试集仍能还原。

## 怎样判断两条数据能否归到一起？

- `template_id` 表示类型，查询和回归都按它匹配。若 API 暴露 `data_type`，它是同一 ID 的只读别名。名称可以重复或改名，不能用来判定类型。
- `template_version_id` 固定字段、约束和渲染协议。模板草稿可编辑，发布版本冻结。有数据的项目通过新批次选用新版，旧批次继续引用原版本。
- 内置 Dialogue 拥有固定模板 ID 和专用图编辑器。它与用户自建模板共用项目、回归和版本 API。

`Template` 保存稳定 ID 和归属（系统或用户）。`TemplateVersion` 保存 `version`、`renderer_key`、`input_schema`、`annotation_schema`、`ui_schema`、`schema_digest` 和 `component_registry_version`。

## 怎样发布一个低代码模板？

1. 在左侧选择 Text、Audio、Choice、Transcript、Group 等注册组件，中间排版，右侧设置字段 key、标签、必填、选项、媒体绑定和显隐条件。
2. 用合成样本预览正常值、空值和错误提示。值的校验与布局独立；动态表达式只允许已注册运算符。用户标签默认保留原文，也可提供翻译。
3. 发布前检查重复 key、未注册组件、无效字段引用、显隐条件循环，以及前后端 schema 方言是否一致。

自定义模板作者可以配置表单字段。首版对话图由系统发布模板版本，固定编辑器处理图结构。

## 回归请求怎样处理？

编辑中的成员选择可以通过[公共草稿函数](draft-service.md)暂存和恢复，用户确认后再执行回归。

请求携带 `dataset_id`、明确的 `accepted_revision_ids` 和幂等键。同一事务内检查权限、来源、终审和模板 ID。

- **有不合格项**：跨模板或修订已失效，返回逐条原因。默认整批拒绝，不做部分写入。
- **重复请求**：同一来源和修订返回原结果。更新到较新合格修订后，旧请求不能让草稿成员倒退。
- **重开终审**：生成新一轮审核。已发布的历史版本继续可读。

## 如何冻结训练集和测试集？

同一 Dataset 只接收同一模板 ID。一次发布默认要求成员的 `template_version_id` 相同。同模板的不同修订可以分别发布；要合并时，显式迁移到同一目标版本，记录源、目标、转换器、结果及失败项。兼容性由明确的版本约束表达。

发布 train/test 版本时，保存选择条件、最终成员和可选的划分种子。同一拆分批次按 `stable_sample_key` 检查交集并拒绝重叠，整张对话图随样本进入同一拆分。跨拆分或来源发现交集时给出提示；近重复检测可后续加入。

发布时按[版本哈希规则](version-hash.md)保存样本摘要、清单摘要和规则版本。导出和评估都读取冻结的成员清单。用当前可变成员重建旧版本，会让同名版本产生不同结果。

## 导出后，平台能说明什么？

例如，工程师导出 `train-v3`，登记方案 “Whisper small fine-tune”，实际使用 JSONL、字段映射和清洗规则。平台保存方案、可选配置引用或备注，以及变换和导出器版本。方案可以填“尚未指定”，之后追加记录。

后台生成文件、核对摘要并完成清单后，才将状态标为 `ready`。重复请求复用原作业，失败可重试。工程师自行训练；这份记录只证明数据已交付及预期用途，不能据此判断训练是否成功或实际超参数。

所有模板的标注导出、重新上传和字段映射共用[标注交换契约](annotation-exchange.md)。

## 实现时查哪些记录？

Dialogue 使用[通用修订与图快照的一对一关系](dialogue-storage.md)，版本成员通过通用修订 ID 读取已冻结的图。

| 对象 | 关键字段与约束 |
| --- | --- |
| SourceItem | workspace_id、batch_id、stable_sample_key、template_version_id、input_artifact_digest |
| AnnotationRevision | id、source_item_id、template_version_id、payload、previous_revision_id、author。提交后不可变 |
| AcceptedItem | source_item_id、accepted_revision_id、通过的最终步骤事件。存在该记录才符合回归资格 |
| Dataset | id、workspace_id、template_id、name |
| DatasetMember | dataset_id、source_item_id、accepted_revision_id。同一来源在同一集合只有一个当前成员 |
| DatasetVersion | id、dataset_id、purpose=train 或 test、成员清单摘要、模板版本集合、父版本、发布者、发布时间 |
| VersionMember | version_id、source_item_id、accepted_revision_id、input_artifact_digest。精确引用内容与版本 |
| ExportRecord | 训练版本、使用者、方案快照、变换和导出器版本、manifest_digest、产物引用、创建与完成时间、状态 |
