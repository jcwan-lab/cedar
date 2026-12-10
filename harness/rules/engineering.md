# 写代码与做评审

修改前按[风险分级](../boundaries/README.md)确认影响。涉及权限、持久化、状态机或验收规则时，先查[风险区](../boundaries/zones.md)的人工检查点。

## 枚举与严格类型约定

Python 和 TypeScript 均属动态或弱边界语言，禁止在业务代码中散落魔法字符串或裸 `dict`/`any`：

- **Python 枚举**：所有有限集合（模块键、客户端类型、状态机状态、错误码、审计动作）统一在 `apps/api/enums/` 按业务域拆文件（如 `enums/access.py`、`enums/templates.py`）使用 `StrEnum` 定义；ORM `CheckConstraint`、Pydantic Schema 和 Service 共用同一份枚举。
- **Pydantic 契约基类**：
  - HTTP 入参统一继承 `CedarInputSchema`（`extra="forbid"`，拒绝未知字段并自动归一化空白）；
  - HTTP 出参与内部 DTO 统一继承 `CedarSchema`（`from_attributes=True`），通过 `apps/api/db/serialization.py` 的 `to_schema` / `to_schema_list` 将 ORM 对象转为具名结构。
- **Web TypeScript 枚举与类型**：枚举按业务域拆分在 `apps/web/src/core/enums/`（`as const` 对象 + 推导联合类型），接口契约按域拆分在 `apps/web/src/core/types/`，与 `/openapi.json` 严格对齐，禁止在组件中手写裸字符串或 `any`。
- **分模块配置（Settings）**：禁止在业务代码中散落 `os.environ.get(...)`。所有环境变量统一在 `apps/api/core/settings.py` 按模块拆分为不可变配置类（`DatabaseSettings`、`AuthSettings`、`StorageSettings`、`BrokerSettings`，后续新模块按需追加）并经 `get_settings()` 读取。
- **枚举与类型同步检查**：`tests/test_enum_sync.py` 校验后端 `StrEnum` 与 `apps/web/src/core/enums/` 集合一致；新增共享枚举时须双端同步。

## Python 与 API 分层

- **单文件规模与职责红线**：所有模块（API、Web、CLI、Worker）严禁出现过度耦合的“上帝文件”。单文件保持单一职责，建议控制在 500 行以内，必要时可放宽至 1000 行；超过 1000 行或承载多个独立子职责时必须拆成子目录包（如 `routers/access/{auth,admin,workspaces}.py`、`jobs/{enqueue,lifecycle,query}.py`）。
- 函数注明输入和返回类型。结构化数据使用 Pydantic、dataclass 或 TypedDict，外部动态数据在进入业务逻辑前归一化。
- 按 `routers/` → `services/` → `db/` 单向依赖组织代码：`routers/` 只做参数校验与调用 `services/`；`services/` 管理写事务并完成 ORM 到 Schema 的转换；`db/models/` 按业务域拆文件，经 `db/models/__init__.py` 统一注册给 Alembic。

## 跨模块改动

改动数据格式时，同时检查生产者、消费者、旧数据和测试样例。对可重试、并发执行的操作，分别验证失败与重放。

代码和样例从公开协议、合成数据独立开发。公司专用实现、真实数据、私有地址和凭据不能进入开源仓库。

## 文档与产品语言

README、Agent 指南和版本计划用中文，写给接手项目的人。[文档写作约定](../../AGENTS.md)

代码标识、API 和默认产品文案用英文。系统文案从语言资源读取，用户内容保留原文。

## 规则放在哪里？

跨版本的工程约定放在这里，具体功能的行为和兼容性要求放进所属版本的设计与测试。能稳定判定的要求用类型、约束或回归测试落实。发现过期说明时更新原文，其他入口链接过去。
