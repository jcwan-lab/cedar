import { CedarSelect } from "../../components/CedarSelect";
import { WebFields, readFields, webTitles, type FormField } from "./WebFields";
import { useRefreshRegistry } from "./PageState";
import { useEffect, useState, useMemo } from "react";
import { navigatorClient, NavigatorError } from "../../core/api/navigator";
import type { Action, Operation, Draft } from "../../core/types/navigator";
import type { Locale } from "../../core/enums";

type Item = {
  lease?: { lease_generation: number; expected_version: number | null } | null;
  description: string;
  id: string;
  label: string;
  template_id: string | null;
  model_id: string | null;
  inputs: string[];
};
type Options = Record<
  "targets" | "projects" | "folders" | "templates" | "datasets" | "models" | "runners",
  Item[]
>;
type State =
  "pending_confirmation" | "succeeded" | "failed" | "cancelled" | "expired" | "stale" | "outcome_unknown";
interface Receipt {
  id: string;
  state: State;
  confirmation: { execution_key: string; version: number; fingerprint: string };
  parameters: Draft | null;
  labels: Record<string, string>;
  expires_at: string;
  resource_id: string | null;
  attempt_id: string | null;
}
interface Props {
  workspace: string;
  workspaceName: string;
  cid: string;
  id: string | null;
  tool: Operation;
  locale: Locale;
  versionId: string | null;
  projectId?: string;
  targetId?: string;
  next?: Operation;
  proceed: (operation: Operation) => void;
  busy: boolean;
  preview: (params: Draft) => Promise<void>;
  open: (action: Action) => void;
}
const controlledTitles = {
  ...webTitles,
  publish_template: ["发布模板", "Publish template"],
  publish_runner: ["发布 Runner", "Publish Runner"],
  freeze_dataset: ["冻结数据集", "Freeze dataset"],
  submit_annotation: ["提交标注", "Submit annotation"],
  submit_review: ["提交审核", "Submit review"],
  trigger_evaluation: ["触发评估", "Trigger evaluation"],
  rerun_evaluation: ["重跑评估", "Rerun evaluation"],
  cancel_evaluation: ["取消评估", "Cancel evaluation"],
  retry_node: ["重试失败节点", "Retry failed node"],
};
const titles = {
  ...controlledTitles,
  update_project: ["编辑项目", "Edit project"],
  create_batch: ["新建批次", "Create batch"],
  update_runner: ["编辑 Runner", "Edit runner"],
  create_runner: ["新建 Runner", "New runner"],
  create_model: ["注册模型", "Register model"],
  create_project: ["创建标注项目", "Create project"],
  create_dataset: ["创建数据集", "Create dataset"],
  create_evaluation_run: ["发起评估", "Run evaluation"],
};
export function operationTitle(tool: Operation, locale: Locale) {
  return titles[tool][locale === "zh-CN" ? 0 : 1];
}
const empty: Options = {
  targets: [],
  projects: [],
  folders: [],
  templates: [],
  datasets: [],
  models: [],
  runners: [],
};

export function WriteCard({
  workspace,
  workspaceName,
  cid,
  id,
  tool,
  locale,
  versionId,
  projectId,
  targetId,
  next,
  proceed,
  busy,
  preview,
  open,
}: Props) {
  const refreshRegistry = useRefreshRegistry();
  const zh = locale === "zh-CN";
  const t = (a: string, b: string) => (zh ? a : b);
  const api = useMemo(() => navigatorClient(workspace), [workspace]);
  const [record, setRecord] = useState<Receipt>();
  const [error, setError] = useState(false);
  const [blocked, setBlocked] = useState(false);
  function unavailable(reason: unknown) {
    if (reason instanceof NavigatorError && [401, 403, 404].includes(reason.status)) {
      setBlocked(true);
      setRecord(undefined);
      setOptions(empty);
    } else setError(true);
  }
  const [editing, setEditing] = useState(!id);
  const [waiting, setWaiting] = useState(false);
  const [fields, setFields] = useState<FormField[]>([]);
  const extended = Object.hasOwn(webTitles, tool);
  const controlled = Object.hasOwn(controlledTitles, tool);
  const [draft, setDraft] = useState<Draft>(
    controlled && targetId
      ? { tool, target_id: targetId }
      : projectId && (tool === "create_project_export" || tool === "migrate_project_data")
        ? { tool, target_id: projectId }
        : versionId && tool === "create_export"
          ? { tool, target_id: versionId }
          : tool === "create_batch" && projectId
            ? { tool, project_id: projectId }
            : tool === "create_evaluation_run" && versionId
              ? { tool, dataset_version_id: versionId }
              : { tool },
  );
  const [json, setJson] = useState("{}");
  const [options, setOptions] = useState<Options>(empty);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const path = "conversations/" + cid + "/actions/" + id;
  const updating = tool === "update_project" || tool === "update_runner";
  const evaluation = tool === "create_evaluation_run";
  const title = operationTitle(tool, locale);
  const states: Record<State, string> = {
    succeeded: controlled
      ? ["create_project_export", "migrate_project_data", "create_export"].includes(tool)
        ? t("已创建本地任务，等待处理", "Local job queued")
        : t("已执行", "Completed")
      : evaluation
        ? t("评估已创建，等待执行", "Evaluation created and queued")
        : updating
          ? t("修改成功", "Updated")
          : t("创建成功", "Created"),
    failed: t("操作失败，请重新核对参数", "Action failed. Check the fields."),
    cancelled: t("已取消", "Cancelled"),
    expired: t("预览已过期", "Preview expired"),
    stale: t("参数或权限已变更，请重新预览", "Preview no longer valid"),
    pending_confirmation: t("待确认", "Awaiting confirmation"),
    outcome_unknown: t("结果待核对，请勿重复提交", "Outcome unknown. Do not submit again."),
  };
  useEffect(() => {
    const ctrl = new AbortController();
    if (id && !editing) {
      api<Receipt>(path, "GET", undefined, ctrl.signal)
        .then((r) => {
          if (!ctrl.signal.aborted) setRecord(r);
        })
        .catch((reason: unknown) => {
          if (!ctrl.signal.aborted) unavailable(reason);
        });
    } else if (controlled || tool === "create_dataset" || evaluation || updating || tool === "create_batch") {
      const dataset = draft.dataset_version_id;
      api<Options & { fields?: FormField[] }>(
        "options?tool=" + tool + "&offset=" + offset + (dataset ? "&dataset=" + dataset : ""),
        "GET",
        undefined,
        ctrl.signal,
      )
        .then(({ fields: spec = [], ...next }) => {
          if (ctrl.signal.aborted) return;
          setFields(spec);
          setOptions((old) => {
            if (!offset) return next;
            const out = { ...old };
            for (const k of Object.keys(old) as (keyof Options)[]) out[k] = [...old[k], ...next[k]];
            return out;
          });
          setMore(Object.values(next).some((items) => items.length === 10));
        })
        .catch((reason: unknown) => {
          if (!ctrl.signal.aborted) unavailable(reason);
        });
    }
    return () => ctrl.abort();
  }, [api, path, id, editing, tool, draft.dataset_version_id, offset]);
  async function review(mode: "confirm" | "cancel" | "check" | "edit") {
    if (waiting || busy) return;
    setWaiting(true);
    setError(false);
    try {
      const next =
        mode === "check"
          ? await api<Receipt>(path)
          : await api<Receipt>(
              path + "/" + (mode === "edit" ? "cancel" : mode),
              "POST",
              mode === "confirm" ? record?.confirmation : undefined,
            );
      setRecord(next);
      if (
        next.state === "succeeded" &&
        record?.state !== "succeeded" &&
        (tool === "create_runner" || tool === "update_runner" || tool === "create_model")
      ) {
        refreshRegistry?.();
      }
      if (mode === "edit" && next.state === "cancelled" && record?.parameters) {
        setDraft(record.parameters);
        setJson(JSON.stringify(record.parameters.inputs ?? {}));
        setEditing(true);
      }
    } catch (reason) {
      unavailable(reason);
    } finally {
      setWaiting(false);
    }
  }
  const datasetReceipt = [
    "update_dataset",
    "derive_dataset_draft",
    "save_item_draft",
    "review_dataset_draft",
  ].includes(tool);
  function navigate() {
    if (!record?.resource_id) return;
    const id = record.resource_id;
    if (tool === "freeze_dataset") open({ kind: "version", destination: "datasets", version: id });
    if ((evaluation || controlled) && record.attempt_id)
      open({ kind: "snapshot", destination: "evaluations", task: id, attempt: record.attempt_id });
    if (tool === "create_model" || tool === "create_runner" || tool === "update_runner")
      open({
        kind: "registry",
        destination: "runners",
        id,
        tab: tool === "create_model" ? "models" : "runners",
      });
    if (tool === "create_batch" && record.labels.project_id)
      open({ kind: "project", destination: "projects", id: record.labels.project_id });
    if (tool === "create_project" || tool === "update_project")
      open({ kind: "project", destination: "projects", id });
    if (record.labels.job_id) open({ kind: "job", destination: "jobs", id: record.labels.job_id });
    if (datasetReceipt || tool === "create_dataset") open({ kind: "dataset", destination: "datasets", id });
  }
  function field(label: string, key: "name" | "description" | "language") {
    return (
      <label>
        {label}
        <input
          className="nav-param"
          required={key === "name"}
          maxLength={key === "description" ? 2000 : key === "language" ? 64 : 128}
          value={draft[key] ?? ""}
          onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
        />
      </label>
    );
  }
  function select(
    label: string,
    key:
      | "target_id"
      | "project_id"
      | "runner_id"
      | "template_version_id"
      | "folder_id"
      | "template_id"
      | "dataset_version_id"
      | "model_version_id"
      | "runner_version_id",
    items: Item[],
  ) {
    const optional = key === "template_id";
    return (
      <label>
        {label}
        <CedarSelect
          reserveSpaceBelow
          ariaLabel={label}
          className="mt-1 w-full"
          placeholder={optional ? t("使用目录模板", "Inherit folder template") : t("请选择", "Select")}
          options={items.map((item) => ({
            value: item.id,
            label: `${item.label} · ${item.id.slice(0, 8)}`,
          }))}
          required={!optional}
          value={draft[key] ?? ""}
          onChange={(value) => {
            setError(false);
            if (key === "target_id") setDraft({ tool, target_id: value });
            else if (updating && (key === "project_id" || key === "runner_id")) {
              const selected = items.find((item) => item.id === value);
              setDraft({
                tool,
                [key]: value,
                name: selected?.label ?? "",
                description: selected?.description ?? "",
              });
            } else if (key === "dataset_version_id") {
              setOffset(0);
              setDraft({ tool, dataset_version_id: value });
              setJson("{}");
            } else if (key === "runner_version_id")
              setDraft({ ...draft, runner_version_id: value, model_version_id: undefined });
            else setDraft({ ...draft, [key]: value || null });
          }}
        />
      </label>
    );
  }
  if (blocked)
    return <p role="alert">{t("权限已变更或操作不可用。", "Access changed or action unavailable.")}</p>;
  const runner = options.runners.find((item) => item.id === draft.runner_version_id);
  const lease = options.targets.find((o) => o.id === draft.target_id)?.lease;
  const labels: Record<string, string> = {
    existing: t("目标已包含的样本", "Samples already present"),
    affected: t("受影响数量", "Affected items"),
    params: t("操作参数", "Parameters"),
    target_id: t("目标 ID", "Target ID"),
    target: t("目标", "Target"),
    members: t("冻结样本数", "Samples to freeze"),
    version: t("版本", "Version"),
    lease: t("租约代次", "Lease generation"),
    purpose: t("用途", "Purpose"),
    node: t("失败节点", "Failed node"),
    decision: t("审核决定", "Review decision"),
    reason: t("退回原因", "Return reason"),
    return_step: t("退回步骤", "Return to"),
    revision: t("标注版本", "Annotation revision"),
    run: t("评估任务", "Evaluation"),
    project: t("项目", "Project"),
    previous_name: t("原名称", "Previous name"),
    previous_description: t("原说明", "Previous description"),
    folder: t("目录", "Folder"),
    template: t("模板", "Template"),
    dataset: evaluation ? t("测试集", "Test dataset") : t("数据集", "Dataset"),
    runner: "Runner",
    model: t("模型", "Model"),
    name: t("名称", "Name"),
    description: t("说明", "Description"),
    language: t("数据语言", "Data language"),
    inputs: t("输入参数", "Inputs"),
  };
  return (
    <section className="nav-card space-y-2 text-sm" aria-label={title}>
      <strong>{title}</strong> · {workspaceName}
      {error && (
        <p role="alert">
          {editing
            ? t("请检查输入参数和权限", "Check parameters and access.")
            : t("请先核对原操作状态，勿重复提交", "Check the original receipt before proceeding.")}
        </p>
      )}
      {editing ? (
        <form
          className="grid gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            // Button-based comboboxes do not participate in native constraint validation.
            const missing = event.currentTarget.querySelector<HTMLButtonElement>(
              'button[role="combobox"][aria-required="true"][value=""]',
            );
            if (missing) {
              setError(false);
              missing.focus();
              missing.click();
              return;
            }
            try {
              if (extended) {
                const params = readFields(fields, new FormData(event.currentTarget));
                setError(false);
                void preview({ ...draft, params });
                return;
              }
              const inputs: unknown = JSON.parse(json);
              if (!inputs || typeof inputs !== "object" || Array.isArray(inputs)) throw Error();
              setError(false);
              void preview(evaluation ? { ...draft, inputs: inputs as Record<string, unknown> } : draft);
            } catch {
              setError(true);
            }
          }}
        >
          {(tool === "create_batch" || tool === "update_project") &&
            select(labels.project, "project_id", options.projects)}
          {tool === "create_batch" &&
            select(
              t("已发布模板版本", "Published template version"),
              "template_version_id",
              options.templates,
            )}
          {tool === "update_runner" && select(labels.runner, "runner_id", options.runners)}
          {controlled && (
            <>
              {select(labels.target, "target_id", options.targets)}
              {extended && options.targets.length > 0 && (
                <WebFields
                  key={draft.target_id}
                  fields={fields}
                  initial={draft.params ?? lease ?? undefined}
                  zh={zh}
                />
              )}
              {options.targets.length === 0 && (
                <p>
                  {t(
                    "没有符合条件的对象。请检查权限和当前状态。",
                    "No eligible targets. Check access and current status.",
                  )}
                </p>
              )}
              {tool === "freeze_dataset" && (
                <label>
                  {labels.purpose}
                  <CedarSelect
                    reserveSpaceBelow
                    ariaLabel={labels.purpose}
                    className="mt-1 w-full"
                    required
                    value={draft.purpose ?? ""}
                    placeholder={t("请选择", "Select")}
                    options={[
                      { value: "train", label: t("训练", "Training") },
                      { value: "test", label: t("测试", "Testing") },
                    ]}
                    onChange={(value) =>
                      setDraft({ ...draft, purpose: value === "test" || value === "train" ? value : undefined })
                    }
                  />
                </label>
              )}
              {tool === "retry_node" && (
                <label>
                  {labels.node}
                  <CedarSelect
                    reserveSpaceBelow
                    ariaLabel={labels.node}
                    className="mt-1 w-full"
                    required
                    value={draft.node ?? ""}
                    placeholder={t("请选择", "Select")}
                    options={(options.targets.find((o) => o.id === draft.target_id)?.inputs ?? []).map(
                      (node) => ({ value: node, label: node }),
                    )}
                    onChange={(node) => setDraft({ ...draft, node })}
                  />
                </label>
              )}
              {tool === "submit_review" && (
                <>
                  <label>
                    {labels.decision}
                    <CedarSelect
                      reserveSpaceBelow
                      ariaLabel={labels.decision}
                      className="mt-1 w-full"
                      required
                      value={draft.decision ?? ""}
                      placeholder={t("请选择", "Select")}
                      options={[
                        { value: "approve", label: t("通过", "Approve") },
                        { value: "return", label: t("退回", "Return") },
                      ]}
                      onChange={(value) =>
                        setDraft({
                          ...draft,
                          decision: value === "approve" || value === "return" ? value : undefined,
                          reason: undefined,
                        })
                      }
                    />
                  </label>
                  {draft.decision === "return" && (
                    <label>
                      {labels.reason}
                      <textarea
                        className="nav-param"
                        required
                        maxLength={500}
                        value={draft.reason ?? ""}
                        onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
                      />
                    </label>
                  )}
                </>
              )}
              {tool === "submit_annotation" && (
                <p>
                  {t(
                    "仅提交最后保存的个人草稿。请先在标注页保存。",
                    "Save your draft on the annotation page first. Only the last saved draft will be submitted.",
                  )}
                </p>
              )}
            </>
          )}
          {!controlled && !evaluation && (
            <>
              {field(labels.name, "name")}
              {tool !== "create_batch" && field(labels.description, "description")}
            </>
          )}
          {tool === "create_dataset" && (
            <>
              {select(labels.folder, "folder_id", options.folders)}
              {select(labels.template, "template_id", options.templates)}
              {field(labels.language, "language")}
            </>
          )}
          {evaluation && (
            <>
              {select(labels.dataset, "dataset_version_id", options.datasets)}
              {select("Runner", "runner_version_id", options.runners)}
              {select(
                labels.model,
                "model_version_id",
                options.models.filter((item) => !runner?.model_id || item.model_id === runner.model_id),
              )}
              <label>
                {labels.inputs} · JSON{" "}
                {runner?.inputs.length ? t("必填 ", "Required ") + runner.inputs.join(", ") : ""}
                <input
                  className="nav-param font-mono"
                  value={json}
                  onChange={(e) => setJson(e.target.value)}
                />
              </label>
            </>
          )}
          {more && (
            <button type="button" className="nav-link" onClick={() => setOffset(offset + 10)}>
              {t("更多选项", "More options")}
            </button>
          )}
          <button
            className="nav-link"
            disabled={busy || (controlled && !options.targets.some((o) => o.id === draft.target_id))}
          >
            {t("预览操作", "Review action")}
          </button>
        </form>
      ) : (
        <>
          <p aria-live="polite">{record ? states[record.state] : t("正在核对…", "Checking…")}</p>
          {record?.parameters && (
            <>
              {controlled && (
                <p role="note">
                  {t(
                    "仅限本地隔离验收。确认后会改变业务状态，无法通过聊天撤回。",
                    "Isolated local test only. Confirming changes the selected resource and cannot be undone in chat.",
                  )}
                </p>
              )}
              {tool === "release_claims" && (
                <p>
                  {t(
                    "将释放此步骤中你的全部预留和编辑租约，保留草稿。",
                    "Releases all your reservations and active leases in this step. Drafts are preserved.",
                  )}
                </p>
              )}
              {tool === "assign_attempt" && !record.parameters?.params?.user_id && (
                <p>{t("将取消当前分配。", "This removes the current assignment.")}</p>
              )}
              {Object.entries({ ...record.parameters, ...record.labels }).map(([k, v]) =>
                labels[k] && (v || (updating && v === "")) ? (
                  <p className="max-h-48 overflow-auto break-all" key={k}>
                    {labels[k]} ·{" "}
                    {typeof v === "object"
                      ? JSON.stringify(v)
                      : k === "decision"
                        ? v === "approve"
                          ? t("通过", "Approve")
                          : t("退回", "Return")
                        : k === "purpose"
                          ? v === "train"
                            ? t("训练", "Training")
                            : t("测试", "Testing")
                          : v || t("（空）", "(empty)")}
                  </p>
                ) : null,
              )}
              <details>
                <summary>{t("对象标识", "Object IDs")}</summary>
                {Object.entries({ ...record.parameters, ...record.labels })
                  .filter(([k, v]) => k.endsWith("_id") && v)
                  .map(([k, v]) => (
                    <p key={k}>
                      {labels[k.slice(0, -3).replace("_version", "")]} · {String(v)}
                    </p>
                  ))}
              </details>
              {evaluation && (
                <p>{t("将启动评估作业，可能产生费用。", "Queues an evaluation, which may incur charges.")}</p>
              )}
              <p>
                {t("有效期至", "Expires")} {new Date(record.expires_at).toLocaleString(locale)}
              </p>
              <div className="flex gap-4">
                <button
                  className="nav-link"
                  disabled={waiting || busy || error}
                  onClick={() => void review("confirm")}
                >
                  {controlled
                    ? t("确认执行", "Confirm action")
                    : updating
                      ? t("确认修改", "Confirm changes")
                      : t("确认创建", "Confirm creation")}
                </button>
                <button
                  className="nav-link"
                  disabled={waiting || busy || error}
                  onClick={() => void review("edit")}
                >
                  {t("修改参数", "Edit fields")}
                </button>
                <button
                  className="nav-link"
                  disabled={waiting || busy || error}
                  onClick={() => void review("cancel")}
                >
                  {t("取消操作", "Cancel action")}
                </button>
              </div>
            </>
          )}
          {(error || record?.state === "outcome_unknown") && (
            <button className="nav-link" disabled={waiting} onClick={() => void review("check")}>
              {t("核对结果", "Check receipt")}
            </button>
          )}
          {record?.resource_id && next && (
            <p>
              <button className="nav-link" disabled={busy} onClick={() => proceed(next)}>
                {t("下一步", "Next")} · {operationTitle(next, locale)}
              </button>
            </p>
          )}
          {controlled && record?.resource_id && (
            <p>
              {t("操作回执", "Receipt")} · {record.id.slice(0, 8)}
            </p>
          )}
          {record?.resource_id &&
            (!controlled ||
              tool === "freeze_dataset" ||
              record.attempt_id ||
              datasetReceipt ||
              record.labels.job_id) && (
              <button className="nav-link" onClick={navigate}>
                {record.labels.job_id ? t("查看作业", "View job") : t("打开", "Open")} ·{" "}
                {(record.labels.job_id ?? record.resource_id).slice(0, 8)}
              </button>
            )}
        </>
      )}
    </section>
  );
}
