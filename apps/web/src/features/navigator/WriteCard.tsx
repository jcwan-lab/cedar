import { useEffect, useState, useMemo } from "react";
import { navigatorClient, NavigatorError } from "../../core/api/navigator";
import type { Action, Operation, Draft } from "../../core/types/navigator";
import type { Locale } from "../../core/enums";

type Item = {
  id: string;
  label: string;
  template_id: string | null;
  model_id: string | null;
  inputs: string[];
};
type Options = Record<"folders" | "templates" | "datasets" | "models" | "runners", Item[]>;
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
  next?: Operation;
  proceed: (operation: Operation) => void;
  busy: boolean;
  preview: (params: Draft) => Promise<void>;
  open: (action: Action) => void;
}
const titles = {
  create_project: ["创建标注项目", "Create project"],
  create_dataset: ["创建数据集", "Create dataset"],
  create_evaluation_run: ["发起评估", "Run evaluation"],
};
export function operationTitle(tool: Operation, locale: Locale) {
  return titles[tool][locale === "zh-CN" ? 0 : 1];
}
const empty: Options = { folders: [], templates: [], datasets: [], models: [], runners: [] };

export function WriteCard({
  workspace,
  workspaceName,
  cid,
  id,
  tool,
  locale,
  versionId,
  next,
  proceed,
  busy,
  preview,
  open,
}: Props) {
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
  const [draft, setDraft] = useState<Draft>(
    tool === "create_evaluation_run" && versionId ? { tool, dataset_version_id: versionId } : { tool },
  );
  const [json, setJson] = useState("{}");
  const [options, setOptions] = useState<Options>(empty);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const path = "conversations/" + cid + "/actions/" + id;
  const evaluation = tool === "create_evaluation_run";
  const title = operationTitle(tool, locale);
  const states: Record<State, string> = {
    succeeded: evaluation
      ? t("评估已创建，等待执行", "Evaluation created and queued")
      : t("创建成功", "Created"),
    failed: t("创建失败，请重新核对参数", "Creation failed. Check the fields."),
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
    } else if (tool !== "create_project") {
      const dataset = draft.dataset_version_id;
      api<Options>(
        "options?tool=" + tool + "&offset=" + offset + (dataset ? "&dataset=" + dataset : ""),
        "GET",
        undefined,
        ctrl.signal,
      )
        .then((next) => {
          if (ctrl.signal.aborted) return;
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
  function navigate() {
    if (!record?.resource_id) return;
    const id = record.resource_id;
    if (evaluation && record.attempt_id)
      open({ kind: "snapshot", destination: "evaluations", task: id, attempt: record.attempt_id });
    if (tool === "create_project") open({ kind: "project", destination: "projects", id });
    if (tool === "create_dataset") open({ kind: "dataset", destination: "datasets", id });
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
    key: "folder_id" | "template_id" | "dataset_version_id" | "model_version_id" | "runner_version_id",
    items: Item[],
  ) {
    const optional = key === "template_id";
    return (
      <label>
        {label}
        <select
          className="nav-param"
          required={!optional}
          value={draft[key] ?? ""}
          onChange={(e) => {
            const value = e.target.value;
            setError(false);
            if (key === "dataset_version_id") {
              setOffset(0);
              setDraft({ tool, dataset_version_id: value });
              setJson("{}");
            } else if (key === "runner_version_id")
              setDraft({ ...draft, runner_version_id: value, model_version_id: undefined });
            else setDraft({ ...draft, [key]: value || null });
          }}
        >
          <option value="">
            {optional ? t("使用目录模板", "Inherit folder template") : t("请选择", "Select")}
          </option>
          {items.map((i) => (
            <option key={i.id} value={i.id}>
              {i.label} · {i.id.slice(0, 8)}
            </option>
          ))}
        </select>
      </label>
    );
  }
  if (blocked) return <p role="alert">{t("权限已变更或操作不可用。", "Access changed or action unavailable.")}</p>;
  const runner = options.runners.find((item) => item.id === draft.runner_version_id);
  const labels: Record<string, string> = {
    folder: t("目录", "Folder"),
    template: t("模板", "Template"),
    dataset: t("测试集", "Test dataset"),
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
            try {
              const inputs: unknown = JSON.parse(json);
              if (!inputs || typeof inputs !== "object" || Array.isArray(inputs)) throw Error();
              setError(false);
              void preview(evaluation ? { ...draft, inputs: inputs as Record<string, unknown> } : draft);
            } catch {
              setError(true);
            }
          }}
        >
          {!evaluation && (
            <>
              {field(labels.name, "name")}
              {field(labels.description, "description")}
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
          <button className="nav-link" disabled={busy}>
            {t("预览操作", "Review action")}
          </button>
        </form>
      ) : (
        <>
          <p aria-live="polite">{record ? states[record.state] : t("正在核对…", "Checking…")}</p>
          {record?.parameters && (
            <>
              {Object.entries({ ...record.parameters, ...record.labels }).map(([k, v]) =>
                labels[k] && v ? (
                  <p key={k}>
                    {labels[k]} · {typeof v === "object" ? JSON.stringify(v) : v}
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
                  {t("确认创建", "Confirm creation")}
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
          {record?.resource_id && (
            <button className="nav-link" onClick={navigate}>
              {t("打开", "Open")} · {record.resource_id.slice(0, 8)}
            </button>
          )}
        </>
      )}
    </section>
  );
}
