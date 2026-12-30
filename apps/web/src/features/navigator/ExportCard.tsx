import { saveArtifact } from "../../core/api/download";
import { useEffect, useRef, useState } from "react";
import { Download, FileArchive, RefreshCw } from "lucide-react";
import { createExportApi } from "../../core/api/datasets";
import { createProjectExportTaskApi, type CreateProjectExportTaskPayload } from "../../core/api/workflow";
import type { ExportFormat } from "../../core/enums";
import type { Message, Resource } from "../../core/types/navigator";
import { useAsyncJobs } from "../jobs/AsyncJobsContext";
import {
  detail,
  history,
  options,
  type History,
  type Kind,
  type Options,
  type RecordRow,
} from "./exports";
import { ExportFields, fieldMapping, type Mapping } from "./ExportFields";
import "./ExportCard.css";

type Props = {
  workspace: string;
  message: Message;
  kind: Kind;
  zh: boolean;
  latest: boolean;
  resource?: Resource;
};

export function ExportCard({ workspace, message, kind, zh, latest, resource }: Props) {
  const [open, setOpen] = useState(latest);
  const [choices, setChoices] = useState<Options>();
  const [target, setTarget] = useState("");
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState(false);
  const [locked, setLocked] = useState(false);
  const ev = message.evidence;
  const focus = resource ? undefined : ev.page?.focus;
  const dataset = kind === "dataset";
  const folder =
    dataset && focus?.view === "folder"
      ? focus.object_id
      : dataset && focus?.view === "exports"
        ? focus.folder_id
        : undefined;
  const current =
    dataset && focus?.view === "dataset"
      ? focus.object_id
      : !dataset && focus?.view === "project"
        ? focus.project_id
        : undefined;
  const resources = ev.resources.filter((r) => r.kind === kind);
  const bound = resource
    ? resource.kind === kind
      ? resource.id
      : undefined
    : resources.length === 1
      ? resources[0].id
      : current;
  const version = resource ? (resource.kind === "version" ? resource.id : undefined) : ev.page?.version_id;
  const title = dataset ? (zh ? "数据集导出" : "Dataset export") : zh ? "标注项目导出" : "Project export";

  useEffect(() => {
    if (!open) return;
    let disposed = false;
    setError(false);
    options(workspace, kind, folder)
      .then((data) => {
        if (disposed) return;
        const selected = bound ?? data.versions.find((v) => v.id === version)?.dataset_id;
        setTarget(data.targets.find((t) => t.id === selected)?.id ?? "");
        setChoices(data);
      })
      .catch(() => {
        if (!disposed) setError(true);
      });
    return () => {
      disposed = true;
    };
  }, [open, workspace, kind, folder, version, bound, retry]);

  if (!open)
    return (
      <button type="button" className={resource ? "nav-link text-xs" : "nav-card"} onClick={() => setOpen(true)}>
        {resource
          ? zh
            ? "导出与下载"
            : "Export & download"
          : title + (zh ? " · 查看与下载" : " · Open downloads")}
      </button>
    );
  const selected = choices?.targets.find((t) => t.id === target);
  return (
    <section className="nav-card nav-export" aria-label={title}>
      <header>
        <FileArchive size={17} />
        {title}
      </header>
      {error ? (
        <div role="alert">
          {zh ? "无法读取导出选项，请检查权限。" : "Cannot load options. Check access."}
          <button className="nav-link" onClick={() => setRetry((n) => n + 1)}>
            {zh ? "重试" : "Retry"}
          </button>
        </div>
      ) : !choices ? (
        <span role="status">{zh ? "正在加载…" : "Loading…"}</span>
      ) : choices.targets.length === 0 ? (
        <span>{zh ? "没有可访问的记录。" : "No accessible records."}</span>
      ) : (
        <>
          <label>
            {dataset ? (zh ? "数据集" : "Dataset") : zh ? "项目" : "Project"}
            <select disabled={locked} value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">{zh ? "请选择" : "Select…"}</option>
              {choices.targets.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.display_id} · {t.name}
                </option>
              ))}
            </select>
          </label>
          {selected && (
            <ExportForm
              key={selected.id}
              workspace={workspace}
              kind={kind}
              target={selected.id}
              versions={choices.versions.filter((v) => v.dataset_id === selected.id)}
              version={version}
              zh={zh}
              setLocked={setLocked}
            />
          )}
        </>
      )}
    </section>
  );
}

type FormProps = Pick<Props, "workspace" | "kind" | "zh"> & {
  target: string;
  versions: Options["versions"];
  version?: string;
  setLocked: (locked: boolean) => void;
};

function ExportForm({ workspace, kind, zh, target, versions, version, setLocked }: FormProps) {
  const dataset = kind === "dataset";
  const { trackJob } = useAsyncJobs();
  const [selected, setSelected] = useState(
    versions.find((v) => v.id === version)?.id ?? (versions.length === 1 ? versions[0].id : ""),
  );
  const [batch, setBatch] = useState("");
  const [status, setStatus] = useState<CreateProjectExportTaskPayload["status"]>("accepted");
  const [search, setSearch] = useState("");
  const [format, setFormat] = useState<ExportFormat>("jsonl");
  const [attachments, setAttachments] = useState(true);
  const [rules, setRules] = useState<Mapping[]>([]);
  const mapping = dataset && format !== "cedar_exchange_v1" ? fieldMapping(rules) : {};
  const [recipe, setRecipe] = useState("");
  const [records, setRecords] = useState<History>();
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [watch, setWatch] = useState<RecordRow>();
  const [review, setReview] = useState(false);
  const [sent, setSent] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const submitting = useRef(false);
  const live = useRef(true);
  const rowVersion = versions.find((v) => v.id === selected);
  const problem = zh ? "无法读取导出，请检查权限后刷新。" : "Could not read export. Check access and refresh.";
  const locked = busy || !!watch;
  const rows = (records?.records ?? []).filter(
    (r) => !dataset || ("dataset_version_id" in r && r.dataset_version_id === selected),
  );

  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  useEffect(() => {
    let disposed = false;
    setError("");
    history(workspace, kind, target)
      .then((data) => {
        if (!disposed) {
          setRecords(data);
          setUnknown(false);
        }
      })
      .catch(() => {
        if (!disposed) setError(problem);
      });
    return () => {
      disposed = true;
    };
  }, [workspace, kind, target, reload, problem]);

  function stop() {
    setWatch(undefined);
    setLocked(false);
    setBusy(false);
    submitting.current = false;
  }
  function follow(row: RecordRow) {
    setSent(false);
    setError("");
    setLocked(true);
    setWatch(row);
  }
  // Only an explicit click arms a download. Never resume automatically from chat history.
  const watching = watch?.id;
  useEffect(() => {
    if (!watching) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const start = Date.now();
    async function poll(id: string) {
      try {
        const row = await detail(workspace, kind, target, id);
        if (disposed) return;
        if (
          row.id !== id ||
          ("dataset_version_id" in row
            ? !dataset || row.dataset_version_id !== selected
            : dataset || row.project_id !== target || row.mode !== "download")
        )
          throw new Error();
        setRecords((old) => old && { ...old, records: [row, ...old.records.filter((r) => r.id !== row.id)] });
        if (row.status === "failed") {
          setError(
            zh ? "导出失败，请检查筛选条件或查看作业。" : "Export failed. Check the filters or job details.",
          );
        } else if (row.status === "ready") {
          if (!row.download_url) throw new Error();
          saveArtifact(
            row.download_url,
            ("filename" in row && row.filename) || "export-" + row.display_id + ".zip",
          );
          setSent(true);
        } else if (Date.now() - start < 600000) {
          setWatch(row);
          timer = setTimeout(() => void poll(id), 2500);
          return;
        } else setError(zh ? "任务仍在处理。稍后可继续等待下载。" : "Still processing. Resume when ready.");
      } catch {
        if (disposed) return;
        setError(problem);
      }
      stop();
    }
    void poll(watching);
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [watching, workspace, kind, target, selected, zh, problem]);

  async function submit() {
    if (!mapping || !review || submitting.current || locked || unknown || !records || (dataset && !rowVersion))
      return;
    submitting.current = true;
    setLocked(true);
    setBusy(true);
    setError("");
    setSent(false);
    try {
      const result = dataset
        ? await createExportApi(
            workspace,
            selected,
            recipe.trim() || "Dataset export",
            format,
            mapping,
            attachments,
          )
        : await createProjectExportTaskApi(workspace, target, {
            mode: "download",
            batch_id: batch || null,
            status,
            search: search.trim() || undefined,
            format: format === "csv" ? "csv" : "jsonl",
            include_attachments: attachments,
          });
      if (!live.current) return;
      if (!result.ok) {
        if (result.status >= 500) throw new Error();
        setError(result.error?.message || problem);
        stop();
        return;
      }
      const row = result.data;
      setReview(false);
      setBusy(false);
      setRecords((old) => old && { ...old, records: [row, ...old.records.filter((r) => r.id !== row.id)] });
      follow(row);
      if (row.job_id) trackJob(row.job_id);
    } catch {
      if (!live.current) return;
      setUnknown(true);
      setReview(false);
      setError(
        zh
          ? "提交结果未知，请刷新记录核对，避免重复导出。"
          : "Result unknown. Refresh records before submitting again.",
      );
      stop();
    }
  }

  const statuses = [
    ["accepted", zh ? "已通过" : "Accepted"],
    ["completed", zh ? "已提交" : "Completed"],
    ["in_progress", zh ? "进行中" : "In progress"],
    ["returned", zh ? "已退回" : "Returned"],
    ["all", zh ? "全部状态" : "All statuses"],
  ];
  const noVersions = dataset && versions.length === 0;
  return (
    <>
      {noVersions ? (
        <p>{zh ? "该数据集还没有冻结版本，请先发布版本。" : "Publish a frozen version before exporting."}</p>
      ) : (
        <fieldset disabled={locked || review}>
          {dataset ? (
            <label>
              {zh ? "冻结版本" : "Frozen version"}
              <select
                value={selected}
                onChange={(e) => {
                  setSelected(e.target.value);
                  setSent(false);
                  setError("");
                }}
              >
                <option value="">{zh ? "选择版本" : "Select version"}</option>
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.version_label} · {v.purpose.toUpperCase()} · {v.member_count} {zh ? "条" : "samples"}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <>
              <label>
                {zh ? "批次" : "Batch"}
                <select value={batch} onChange={(e) => setBatch(e.target.value)}>
                  <option value="">{zh ? "全部批次" : "All batches"}</option>
                  {records?.batches.map((b) => (
                    <option value={b.id} key={b.id}>
                      {b.display_id} · {b.name}
                    </option>
                  ))}
                </select>
              </label>
              <div className="export-pair">
                <label>
                  {zh ? "标注状态" : "Annotation status"}
                  <select value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
                    {statuses.map(([key, text]) => (
                      <option value={key} key={key}>
                        {text}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {zh ? "关键词" : "Keyword"}
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder={zh ? "可选" : "Optional"}
                  />
                </label>
              </div>
            </>
          )}
        </fieldset>
      )}
      {!dataset && records && !review && !locked && (
        <div className="export-links">
          <a
            download
            href={`/api/workspaces/${workspace}/${batch ? "batches/" + batch : "projects/" + target}/source-data`}
          >
            {zh ? "下载原始数据 ZIP" : "Download source ZIP"}
          </a>
          {batch && (
            <a download href={`/api/workspaces/${workspace}/batches/${batch}/export-accepted`}>
              {zh ? "已通过标注 JSONL" : "Accepted JSONL"}
            </a>
          )}
        </div>
      )}
      {(!dataset || rowVersion) && (
        <>
          {!review && (
            <div className="export-list">
              <header>
                {zh ? "已有导出" : "Existing exports"}
                <button
                  type="button"
                  disabled={locked}
                  title={zh ? "刷新记录" : "Refresh exports"}
                  onClick={() => setReload((n) => n + 1)}
                >
                  <RefreshCw size={14} />
                </button>
              </header>
              {!records && !error && <small>{zh ? "加载中…" : "Loading…"}</small>}
              {records && !rows.length && (
                <small>{zh ? "暂无记录，可在下方新建导出。" : "No exports yet. Create one below."}</small>
              )}
              {rows.map((r) => (
                <div className="export-row" key={r.id}>
                  <div>
                    <b>
                      {r.display_id} · {r.export_format?.toUpperCase()} ·{" "}
                      {r.include_attachments ? (zh ? "含附件" : "With files") : zh ? "无附件" : "No files"}
                    </b>
                    <small>
                      {new Date(r.created_at).toLocaleString(zh ? "zh-CN" : "en")} ·{" "}
                      {"recipe_name" in r
                        ? r.recipe_name
                        : [r.batch_name || (zh ? "全部批次" : "All batches"), r.status_filter, r.search_query]
                            .filter(Boolean)
                            .join(" · ")}
                    </small>
                  </div>
                  {r.status === "failed" ? (
                    <small>{zh ? "失败" : "Failed"}</small>
                  ) : (
                    <button type="button" disabled={locked} onClick={() => follow(r)}>
                      {r.status === "ready" ? (zh ? "下载" : "Download") : zh ? "等待下载" : "Wait & download"}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
          {watch ? (
            <div role="status">
              {zh ? "正在准备 ZIP" : "Preparing ZIP"} · {watch.progress_percent}%
              <progress max={100} value={watch.progress_percent} />
              <button type="button" className="nav-link" onClick={stop}>
                {zh ? "停止等待，任务继续执行" : "Stop waiting and keep job running"}
              </button>
            </div>
          ) : sent ? (
            <div role="status">
              {zh
                ? "已请求浏览器下载。如未开始，请点击上方下载。"
                : "Download requested. Click Download above if it did not start."}
            </div>
          ) : null}
          {!watch && records && !unknown && (
            <fieldset disabled={busy}>
              <header>{review ? (zh ? "确认导出范围" : "Review export") : zh ? "新建导出" : "New export"}</header>
              <fieldset disabled={review}>
                <div className="export-pair">
                  <label>
                    {zh ? "格式" : "Format"}
                    <select value={format} onChange={(e) => setFormat(e.target.value as ExportFormat)}>
                      <option value="jsonl">JSONL</option>
                      <option value="csv">CSV</option>
                      {dataset && <option value="cedar_exchange_v1">CEDAR Exchange v1</option>}
                    </select>
                  </label>
                  <label className="export-toggle">
                    <input
                      type="checkbox"
                      checked={attachments}
                      onChange={(e) => setAttachments(e.target.checked)}
                    />
                    {zh ? "包含附件" : "Include files"}
                  </label>
                </div>
                {dataset && (
                  <label>
                    {zh ? "方案名称" : "Recipe name"}
                    <input
                      maxLength={128}
                      value={recipe}
                      placeholder="Dataset export"
                      onChange={(e) => setRecipe(e.target.value)}
                    />
                  </label>
                )}
                {dataset && format !== "cedar_exchange_v1" && (
                  <ExportFields zh={zh} rules={rules} onChange={setRules} />
                )}
              </fieldset>
              {review ? (
                <div className="export-links">
                  <button type="button" onClick={() => setReview(false)}>
                    {zh ? "修改" : "Edit"}
                  </button>
                  <button type="button" className="export-primary" onClick={() => void submit()}>
                    <Download size={15} />
                    {zh ? "确认导出并下载" : "Confirm export & download"}
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="export-primary"
                  disabled={!mapping}
                  onClick={() => {
                    setReview(true);
                    setError("");
                    setSent(false);
                  }}
                >
                  {zh ? "预览导出" : "Preview export"}
                </button>
              )}
            </fieldset>
          )}
        </>
      )}
      {error && <div role="alert">{error}</div>}
    </>
  );
}
