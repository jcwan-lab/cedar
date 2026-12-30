# 工作流步骤与参与权限

新建批次时，直接给每个步骤选择工作区成员或人员组。已有批次在「项目管理 → 步骤分配」中调整。普通成员在「我的任务」领取获分配的步骤。

例如，批次 A 把标注交给普通话组，审核交给小林。批次 B 可以让小林标注、普通话组审核。两批任务互不授权。即使同一个人同时参与标注和审核，默认也不能审核自己的标注。

## 谁能做什么

| 身份或条件 | 能力 |
| --- | --- |
| 平台管理员 | 管理平台账号和工作区。访问业务数据仍需工作区授权 |
| 工作区管理员 | 管理工作区成员、模块、人员组、目录和批次。领取任务仍需被分配 |
| 有项目模块权限的成员 | 配置步骤和分配对象，查看项目进度、管理任务 |
| 步骤参与人 | 领取该步骤的任务，按租约保存、提交或审核。无需项目管理模块 |
| 数据集操作人 | 同时受数据集模块和目录访问规则约束。获得任务不会授予数据集权限 |

人员组是一个工作区内可复用的名单。步骤保存个人 ID 和组 ID，读取时按最新组员关系展开并去重，只保留当前工作区的有效账号。退出一个组后如仍有个人分配或其他组分配，资格保留。移出工作区还会清理个人分配，重新加入不会恢复。

## 从请求读代码

以下路径都相对于 `/api/workspaces/{workspace_id}`。

1. [Web 选择器](../../apps/web/src/features/projects/StepParticipants.tsx) 通过 `GET /workflow/options` 和 `GET /groups` 加载候选人。仅返回候选人的 ID 和用户名，以及可绑定的已发布模板名称、版本号和版本 ID。无需模板管理权限。
2. [新建批次](../../apps/api/services/templates.py) 支持 `POST /projects/{project_id}/batches` 携带 `steps`，批次与步骤同事务保存。先建批次的客户端可再调用 `POST /batches/{batch_id}/steps`。已有步骤的顺序和类型保持冻结。
3. [步骤配置](../../apps/api/services/workflow/setup.py) 通过 `PATCH /batches/{batch_id}/steps/{step_id}` 更新分配。省略 `assignment` 只更新领取策略。传入时整体替换该步骤的个人和组，省略的名单视为空。重复 ID、工作区外对象、无效个人和没有任何有效参与人的配置均返回 422。
4. [资格计算](../../apps/api/services/groups.py) 供[个人队列](../../apps/api/services/workflow/tasks_view.py)、[领取和改派](../../apps/api/services/workflow/claiming.py)、[提交](../../apps/api/services/workflow/execution.py)和 Navigator 使用。调整名单后，失去资格的人的编辑租约、预留和指定执行人会被清除，草稿和已提交的记录保留。若因退组等原因人数变为零，需要在步骤分配中补员。
5. [数据集修改后的验收](../../apps/api/services/datasets/reviews.py) 使用来源批次最后一个审核或验收步骤的参与人。纯标注批次由工作区管理员在步骤分配页通过 `PUT /batches/{batch_id}/dataset-reviewers` 指定。无人可验收时阻止发布。修改人始终不能验收自己的修改。

例如，将一个已有步骤改为仅分配给指定人员组，PATCH 请求体如下。实际使用时替换为当前工作区的组 ID。

```json
{
  "assignment": {
    "assigned_user_ids": [],
    "assigned_group_ids": ["abf2fc30-d802-4277-91ab-ad04dd007df6"]
  }
}
```

## 升级旧数据

先备份数据库，停止旧版本写入，再统一升级 API、Web 和调用方。旧的 `/projects/{id}/roles` 系列接口已移除，步骤不再接受 `allowed_role`。完整步骤名单只对项目模块开放，个人客户端用 `GET /tasks/projects` 获取自己的队列。

[d108 迁移](../../apps/api/db/migrations/versions/d108_step_assignments.py) 按升级前的有效授权范围回填。历史角色表与原步骤配置仅留作归档，不参与鉴权。

| 旧步骤 | 迁移结果 |
| --- | --- |
| 未指定组 | 复制该项目对应角色的工作区成员及人员组 |
| 指定了组 | 仅保留指定组与对应角色已绑定组的交集，排除个人直配 |
| 交集为空 | 维持无人可领，管理员补员前不扩大权限 |
| 纯标注批次 | 将原审核员和组保存为该批次的数据集重新验收名单 |

迁移不会重建任务、修改历史提交、清空草稿或重新计算已验收结果。升级后抽查限定组、纯标注批次和在途任务。新分配无法无损还原成项目级权限，迁移拒绝直接降级。回退需将升级前的数据库快照和旧应用一并恢复，恢复前先处理升级后新增的写入。

## 本地验证

在仓库根目录运行 `./dev/test.sh tests/test_step_assignments.py tests/test_workflow.py`。检查迁移、空名单拒绝、重叠分配、退组、租约回收和禁止自审。脚本使用临时 PostgreSQL。

构建 Web 后，在可用 Chrome 且 Node 能解析 `playwright-core` 的环境运行 `./dev/test.sh tests/step_assignments_browser.py`。测试只连接回环地址，用临时账号验证新建三步批次和将组分配切换为个人分配。
