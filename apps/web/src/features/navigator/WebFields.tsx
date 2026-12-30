import { CedarSelect } from "../../components/CedarSelect";
import { useState } from "react";

export const webTitles = {
  configure_batch_steps: ["配置批次步骤", "Configure batch steps"],
  update_batch_step: ["修改批次步骤", "Edit batch step"],
  import_batch_samples: ["导入批次样本", "Import batch samples"],
  import_preannotations: ["导入预标注", "Import mapped preannotations"],
  import_dialogue_package: ["导入对话包", "Import dialogue package"],
  assign_attempt: ["分配任务", "Assign task"],
  cancel_work_item: ["取消工作项", "Cancel work item"],
  create_project_export: ["创建项目导出", "Export project"],
  migrate_project_data: ["迁移项目数据", "Migrate project data"],
  claim_task: ["领取任务", "Claim a task"],
  open_reserved: ["打开预留任务", "Open reserved task"],
  release_claims: ["释放预留任务", "Release remaining reservations"],
  save_attempt_draft: ["保存标注草稿", "Save annotation draft"],
  skip_attempt: ["跳过当前任务", "Skip active task"],
  create_template: ["新建模板", "New template"],
  create_template_version: ["创建模板版本", "Create template version"],
  update_template_version: ["编辑模板草稿", "Edit template draft"],
  create_folder: ["创建数据集目录", "Create dataset folder"],
  update_folder: ["编辑数据集目录", "Edit dataset folder"],
  move_folder: ["移动数据集目录", "Move dataset folder"],
  update_dataset: ["编辑数据集", "Edit dataset"],
  derive_dataset_draft: ["派生数据集草稿", "Derive dataset draft"],
  review_dataset_draft: ["审核数据集草稿", "Review dataset draft"],
  save_item_draft: ["保存样本草稿", "Save sample draft"],
  create_export: ["创建导出", "Create export"],
  create_runner_version: ["新建Runner版本", "Create Runner version"],
  update_runner_version: ["编辑Runner版本", "Edit Runner version"],
  create_model_version: ["创建模型版本", "Create model version"],
};

export interface FormField {
  name: string;
  initial: string;
  required: boolean;
  kind: "integer" | "text" | "uuid" | "json" | "boolean";
  choices: string[];
}

const labels: Record<string, string> = {
  steps: "步骤",
  assignment: "替换步骤参与人员",
  claim_mode: "领取方式",
  max_reserved_per_user: "每人最多预留",
  lease_seconds: "租约秒数",
  reservation_seconds: "预留秒数",
  allow_self_review: "允许自审",
  samples: "样本",
  file_format: "文件格式",
  content: "导入内容",
  sample_key_field: "样本键字段",
  input_mapping: "输入映射",
  annotation_mapping: "标注映射",
  mode: "模式",
  user_id: "用户 ID（留空取消分配）",
  reason: "原因",
  batch_id: "批次 ID",
  status: "状态",
  search: "搜索",
  format: "格式",
  include_attachments: "包含附件",
  target_dataset_id: "目标数据集 ID",
  count: "数量",
  payload: "草稿内容",
  expected_version: "预期草稿版本",
  lease_generation: "租约代次",
  cooldown_seconds: "冷却秒数",
  name: "名称",
  description: "说明",
  renderer_key: "渲染器",
  input_schema: "输入结构",
  annotation_schema: "标注结构",
  ui_schema: "界面结构",
  parent_id: "上级目录 ID",
  template_id: "模板 ID",
  clear_template: "清除模板",
  new_parent_id: "新上级目录 ID（留空移至根目录）",
  language: "数据语言",
  folder_id: "目录 ID",
  draft_version_id: "草稿版本 ID",
  approved: "审核通过",
  source_item_id: "源样本 ID",
  baseline_revision_id: "基线修订 ID",
  recipe_name: "方案名",
  export_format: "导出格式",
  field_mapping: "字段映射",
  transforms: "转换",
  notes: "备注",
  bound_model_id: "绑定模型 ID",
  compatible_template_versions: "兼容模板版本",
  namespace: "命名空间",
  workflow_template_name: "工作流模板名",
  workflow_template_spec: "工作流定义",
  dependency_digests: "依赖摘要",
  resource_preset: "资源配置",
  output_schema: "输出结构",
  version_label: "版本标签",
  source_type: "来源类型",
  image_digest: "镜像摘要",
  endpoint_url: "服务地址",
  endpoint_version: "服务版本",
  reproducibility_note: "复现说明",
};
const examples: Record<string, string> = {
  assignment: '{"assigned_user_ids":["<user UUID>"],"assigned_group_ids":[]}',
  steps: '[{"name":"Label","kind":"annotate","assigned_user_ids":["<user UUID>"]}]',
  samples: '[{"stable_sample_key":"s1","input_payload":{}}]',
  compatible_template_versions: "[1]",
};
export function readFields(fields: FormField[], data: FormData) {
  const result: Record<string, unknown> = {};
  for (const { name, kind, required } of fields) {
    const raw = data.get("params." + name);
    if (typeof raw !== "string" || !raw.trim()) {
      if (required) throw Error();
      if (name === "new_parent_id") result[name] = null;
      continue;
    }
    if (kind === "integer" && !Number.isSafeInteger(Number(raw))) throw Error();
    result[name] =
      kind === "json"
        ? JSON.parse(raw)
        : kind === "integer"
          ? Number(raw)
          : kind === "boolean"
            ? raw === "true"
            : raw;
  }
  return result;
}
export function WebFields({
  fields,
  initial,
  zh,
}: {
  fields: FormField[];
  initial?: Record<string, unknown>;
  zh: boolean;
}) {
  const [selected, setSelected] = useState<Record<string, string>>({});
  return (
    <>
      {fields.map((field) => {
        const { kind, name, required } = field;
        const value = initial?.[name];
        const attrs = {
          className: "block w-full rounded border p-1",
          name: "params." + name,
          required,
          defaultValue:
            value == null ? field.initial : kind === "json" ? JSON.stringify(value) : String(value),
        };
        const choices = kind === "boolean" ? ["true", "false"] : field.choices;
        const title = zh
          ? labels[name]
          : name === "user_id"
            ? "User ID (blank to unassign)"
            : name === "new_parent_id"
              ? "Parent ID (blank for root)"
              : name.replaceAll("_", " ");
        return (
          <label key={name}>
            {title}
            {required ? " *" : ""}
            {kind === "json" ? " · JSON" : ""}
            {choices.length > 0 ? (
              <CedarSelect
                reserveSpaceBelow
                ariaLabel={title}
                className="mt-1 w-full"
                required={required}
                value={selected[name] ?? attrs.defaultValue}
                onChange={(next) => setSelected((old) => ({ ...old, [name]: next }))}
                name={attrs.name}
                placeholder="—"
                options={choices.map((v) => ({
                  value: v,
                  label: kind === "boolean" ? (v === "true" ? (zh ? "是" : "Yes") : zh ? "否" : "No") : v,
                }))}
              />
            ) : kind === "json" || name === "content" ? (
              <textarea
                {...attrs}
                rows={4}
                spellCheck={false}
                placeholder={kind === "json" ? (examples[name] ?? "{}") : undefined}
              />
            ) : (
              <input
                {...attrs}
                readOnly={
                  value != null &&
                  (name === "lease_generation" ||
                    (name === "expected_version" && initial?.lease_generation != null))
                }
                type={kind === "integer" ? "number" : "text"}
                placeholder={kind === "uuid" ? "UUID" : undefined}
              />
            )}
          </label>
        );
      })}
    </>
  );
}
