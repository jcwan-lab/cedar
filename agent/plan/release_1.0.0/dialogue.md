# Dialogue 图的无损往返契约

Dialogue 作为一个内置模板注册。UI 可用图编辑器呈现，服务端和数据集接受同一套版本化图契约。上下文继承、左右横向关系、边接入的端口、同级顺序、画布位置是五类不同的信息。画面上靠左不代表语义上的第一条边。

## 持久化与交换

- GraphRevision 以不可变 JSONB 快照保存完整图，连同 schema_version、模板 ID/版本及 canonical_digest。nodes[] 与 edges[] 显式存储；可生成用于查询的索引，导出以快照为准。存在 parent_id 的旧格式最多作为输入适配器，未提供的横向关系需报告为信息缺失。
- 节点含稳定 id、内容、端口、坐标。边含稳定 id、source、source_port、target、target_port、kind 和 order。kind=next 表示有向上下文，kind=lateral 表示显式横向连接。分支 order 在 (source, kind) 内唯一；来自多个父节点的汇合边各自保留。端口 ID 独立于用户看到的本地化名称。roots 为显式有序入口列表。
- 编辑器把 source_port/target_port 映射到 sourceHandle/targetHandle。移动节点只改变 position；交换两个分支顺序只改 order；拖动一条边到另一个端口才改端口。自动布局须经用户操作后才写回。边上条件、标签等扩展保存在版本化 extensions，转换器保留允许的扩展数据。[React Flow Edge API](https://reactflow.dev/api-reference/types/edge)
- 导入先解析交换版本、节点/边唯一 ID，再验证端点存在、端口方向、roots、顺序和 next 子图无环。横向连边单独校验，可以跨分支；计算根与祖先只使用 next。错误指明 JSON 路径与源 ID。未知主版本或未支持的语义字段拒绝写入，已声明可透传的 extensions 保留。整图成功后一次提交。
- 复制到另一项目时内部数据库主键可以变化，交换 ID、关系与可见布局保持原值，交换 ID 在图内唯一。规范化可按 ID 排序 nodes/edges、规范化 JSON 对象键。roots、端口列表、显式 order、坐标、边的方向和扩展值须完整比较。数据回归及导出引用已接受图修订。

## 可复跑的金样

[分支、横向边与汇合图](fixtures/dialogue-branches.json)故意先列出右分支。ask 左端口去 pickup，右端口去 delivery，同时 pickup 右端口还单向连向 delivery 左端口。两条路径分别进入 confirm 左、右端口。只保存 parent_id 会丢失横向边、汇合或两端端口。边数组的物理顺序也不能恢复业务顺序。

验收以“导入 → 写库 → 关闭页面 → 重新加载 → 保存 → 回归至版本 → 导出 → 在空项目再导入”为路径。断言两次 canonical graph 相等，并单独断言左右端口、order、五条有向边、坐标和根列表。再加四个反例：交换左右端口应被差异检测发现；删除横向边应失败；新增指向不存在端口应拒收且无半张图；合法共享子节点应能保存。后续增加多个根、Unicode 文本、扩展字段与同一对节点不同端口的回归。
