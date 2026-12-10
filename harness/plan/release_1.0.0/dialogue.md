# 怎样保证对话图导出再导入后仍然相同？

先看[示例对话图](fixtures/dialogue-branches.json)。`ask` 左端口连到 `pickup`，右端口连到 `delivery`。此外，`pickup` 的右端口还能横向连到 `delivery` 的左端口。两条分支最终从不同端口进入 `confirm`。

样例文件故意先列右分支。仅保存 `parent_id` 无法还原横向边、汇合和端口。画布上的左右位置、数组排列和业务分支顺序也各有含义。

## 持久化保存什么？

修订表的归属、提交事务及导出映射见[Dialogue 标注存储](dialogue-storage.md)。

Dialogue 是内置模板，编辑器、服务端、数据集共用版本化的图契约。`GraphRevision` 用不可变 JSONB 快照记录完整图，以及 `schema_version`、模板 ID/版本和 `canonical_digest`。查询可建立索引，导出以快照为准。

| 图中的对象 | 要保留的内容 |
| --- | --- |
| 节点 `nodes[]` | 稳定 ID、内容、端口列表和坐标 |
| 边 `edges[]` | 稳定 ID、`source`、`source_port`、`target`、`target_port`、`kind` 和 `order` |
| 入口 `roots` | 显式有序的根节点列表 |
| `extensions` | 契约允许透传的版本化数据，如边的条件和标签 |

`kind=next` 表示上下文方向，`kind=lateral` 表示横向连接。`order` 在同一 `(source, kind)` 内唯一。多个父节点汇合时保留每条边。端口 ID 独立于本地化名称。

## 在编辑器里，哪种操作会改哪项数据？

移动节点只改 `position`；交换分支顺序只改 `order`；重新接线才改变端口。自动布局须经用户操作后才写回。编辑器将 `source_port/target_port` 映射到 React Flow 的 `sourceHandle/targetHandle`。[Edge API](https://reactflow.dev/api-reference/types/edge)

画布选型、撤销、布局计算和性能目标见[Dialogue 编辑器](dialogue-editor.md)。

## 导入与导出规则

1. 解析交换版本，检查节点和边的 ID 在图内唯一，再验证端点存在、端口方向、入口、顺序和 `next` 子图无环。横向边允许跨分支，根和祖先只按 `next` 计算。
2. 未知主版本或未支持的语义字段拒绝写入；允许透传的扩展保留。旧文件只有 `parent_id` 时可用输入适配器，须报告缺失的横向信息。错误指向 JSON 路径和源 ID。整图成功才提交。
3. 复制到新项目时，内部数据库主键可以变化。交换 ID、关系和可见布局必须保持。回归和导出引用已经接受的图修订。

单独下载对话训练样本或上传已有 messages 文件时，按[Dialogue JSONL 与完整包](annotation-exchange.md)处理。系统提示词是有序的 system 节点。图级可选字段 tools 和 parallel_tool_calls 保存本次对话的函数清单和并行设置。节点按角色保留 text（对应 content）、weight、tool_calls 或 tool_call_id，调用与结果可按 ID 关联。

## 验收时怎么比较？

导入并写库，关闭页面，重新加载后保存。将样本回归并发布版本，导出，再导入空项目。

规范化时可按 ID 排序节点和边、排序 JSON 对象键。比较两次规范图时，单独核对**五条有向边、两端端口、分支顺序、坐标、有序根、端口列表及扩展值**。

- 交换左右端口或删除横向边，比较必须发现差异。
- 导入不存在的端口，整图拒收，数据库里不能留下半张图。
- 合法的共享子节点可以保存。后续回归再覆盖多根、Unicode 文本、扩展字段和同一对节点经不同端口相连。
