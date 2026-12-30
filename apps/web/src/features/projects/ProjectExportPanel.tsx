import { matchesDisplayId, RecordId } from "../../components/RecordId";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Chip, Input, Switch } from "@heroui/react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Database,
  Download,
  ExternalLink,
  FileArchive,
  FileSpreadsheet,
  Loader2,
  Paperclip,
  RefreshCw,
  Search,
  User,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { fetchDatasets } from "../../core/api/datasets";
import { withAttachmentDownload } from "../../core/api/jobs";
import {
  createProjectExportTaskApi,
  fetchProjectDetailsApi,
  fetchProjectExportTaskDetailApi,
  fetchProjectExportTasksApi,
  type ProjectBatchProgress,
  type ProjectDetails,
} from "../../core/api/workflow";
import {
  BACKGROUND_JOB_STATUSES,
  EXPORT_STATUSES,
  PROJECT_EXPORT_MODES,
  type ExportStatus,
  type Locale,
  type ProjectExportMode,
} from "../../core/enums";
import type { DatasetSummary, ProjectExportTask } from "../../core/types/datasets";
import { useAsyncJobs } from "../jobs/AsyncJobsContext";

interface ProjectExportPanelProps {
  workspaceId: string;
  projectId: string;
  batches: ProjectBatchProgress[];
  locale: Locale;
}

function taskStatusColor(
  status: ExportStatus,
): "success" | "warning" | "danger" | "accent" | "default" {
  if (status === EXPORT_STATUSES.READY) return "success";
  if (status === EXPORT_STATUSES.FAILED) return "danger";
  if (status === EXPORT_STATUSES.RUNNING) return "accent";
  return "warning";
}

export function ProjectExportPanel({
  workspaceId,
  projectId,
  batches,
  locale,
}: ProjectExportPanelProps) {
  const isZh = locale === "zh-CN";
  const { jobs, jobsById, openTimeline, refreshJobs, trackJob } = useAsyncJobs();

  // Upper section: filter & export mode controls
  const [search, setSearch] = useState("");
  const [batchId, setBatchId] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "accepted" | "completed" | "in_progress" | "returned">(
    "accepted",
  );
  const [mode, setMode] = useState<ProjectExportMode>(PROJECT_EXPORT_MODES.DOWNLOAD);
  const [exportFormat, setExportFormat] = useState<"jsonl" | "csv">("jsonl");
  const [includeAttachments, setIncludeAttachments] = useState(true);
  const [targetDatasetId, setTargetDatasetId] = useState("");

  // Preview + datasets + lower section task list
  const [preview, setPreview] = useState<ProjectDetails | null>(null);
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [tasks, setTasks] = useState<ProjectExportTask[]>([]);
  const [taskSearch, setTaskSearch] = useState("");
  const visibleTasks = taskSearch.trim()
    ? tasks.filter(task => matchesDisplayId(task.display_id, taskSearch.trim()))
    : tasks;
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; jobId: string | null } | null>(null);

  const loadPreviewAndDatasets = useCallback(async () => {
    const [dRes, dsRes] = await Promise.all([
      fetchProjectDetailsApi(workspaceId, projectId, {
        search: search.trim() || undefined,
        batchId: batchId || undefined,
        status: statusFilter,
      }),
      fetchDatasets(workspaceId, undefined, 100, 0),
    ]);
    if (dRes.ok) setPreview(dRes.data);
    if (dsRes.ok) {
      setDatasets(dsRes.data.items);
      if (dsRes.data.items.length > 0 && !targetDatasetId) {
        setTargetDatasetId(dsRes.data.items[0].id);
      }
    }
  }, [workspaceId, projectId, search, batchId, statusFilter, targetDatasetId]);

  const loadTasks = useCallback(async () => {
    setLoadingTasks(true);
    const res = await fetchProjectExportTasksApi(workspaceId, projectId);
    setLoadingTasks(false);
    if (res.ok) setTasks(res.data);
    else setError(res.error?.message ?? "Failed to load export tasks");
  }, [workspaceId, projectId]);

  useEffect(() => {
    void loadPreviewAndDatasets();
  }, [loadPreviewAndDatasets]);

  useEffect(() => {
    void loadTasks();
  }, [loadTasks]);

  // Auto-refresh task list whenever a relevant background job updates status
  const jobFingerprint = useMemo(() => {
    return jobs
      .filter(j => j.subject_type === "project_export_task")
      .map(j => `${j.id}:${j.status}:${j.progress_percent}`)
      .join("|");
  }, [jobs]);

  const prevFpRef = useRef(jobFingerprint);
  useEffect(() => {
    if (prevFpRef.current !== jobFingerprint) {
      prevFpRef.current = jobFingerprint;
      void loadTasks();
    }
  }, [jobFingerprint, loadTasks]);

  const matchedCount = preview?.items.length ?? 0;
  const acceptedCount = useMemo(
    () => preview?.items.filter(i => Boolean(i.accepted_revision_id)).length ?? 0,
    [preview],
  );

  async function handleStartExport() {
    setError(null);
    setNotice(null);
    if (mode === PROJECT_EXPORT_MODES.MIGRATE && !targetDatasetId) {
      setError(isZh ? "请选择迁移目标数据集。" : "Please select a target dataset for migration.");
      return;
    }

    setSubmitting(true);
    const res = await createProjectExportTaskApi(workspaceId, projectId, {
      mode,
      batch_id: batchId || null,
      status: statusFilter,
      search: search.trim() || undefined,
      format: mode === PROJECT_EXPORT_MODES.DOWNLOAD ? exportFormat : "jsonl",
      include_attachments: mode === PROJECT_EXPORT_MODES.DOWNLOAD ? includeAttachments : false,
      target_dataset_id: mode === PROJECT_EXPORT_MODES.MIGRATE ? targetDatasetId : null,
    });
    setSubmitting(false);

    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create export task");
      return;
    }

    const created = res.data;
    if (created.job_id) {
      trackJob(created.job_id);
    }
    setTaskSearch("");
    setTasks(prev => [created, ...prev.filter(t => t.id !== created.id)]);
    setNotice({
      text:
        mode === PROJECT_EXPORT_MODES.DOWNLOAD
          ? isZh
            ? `已创建异步下载导出任务（ZIP 内含 ${exportFormat.toUpperCase()}${includeAttachments ? " + 音频等附件" : "，不含附件"}），完成后可点击下方任务列表最右侧按钮下载。`
            : `Async ZIP export task queued (${exportFormat.toUpperCase()}${includeAttachments ? " + attachments" : ", metadata only"}). Click Download on the right once ready.`
          : isZh
            ? "已创建异步数据集迁移任务，可在下方任务列表或统一时间线中查看实时进度。"
            : "Async dataset migration task queued. Track real-time progress below or in the unified timeline.",
      jobId: created.job_id,
    });
    void refreshJobs();
    window.setTimeout(() => {
      void loadTasks();
    }, 350);
  }

  async function handleDownloadTask(task: ProjectExportTask) {
    setError(null);
    setDownloadingId(task.id);
    // Fetch fresh presigned URL so expired links never fail
    const res = await fetchProjectExportTaskDetailApi(workspaceId, projectId, task.id);
    setDownloadingId(null);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to fetch download link");
      return;
    }
    const fresh = res.data;
    setTasks(prev => prev.map(t => (t.id === fresh.id ? fresh : t)));
    if (!fresh.download_url) {
      setError(isZh ? "导出文件尚未生成完成，请稍后再试。" : "Export artifact is not ready yet.");
      return;
    }
    const a = document.createElement("a");
    a.href = withAttachmentDownload(fresh.download_url);
    a.download = fresh.filename ?? `export-${fresh.id.slice(0, 8)}.zip`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  return (
    <div className="space-y-5">
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-200 bg-cedar-primary-soft px-4 py-3 text-xs text-indigo-950">
          <span>{notice.text}</span>
          {notice.jobId && (
            <Button size="sm" variant="secondary" onPress={() => openTimeline(notice.jobId)}>
              <Clock className="h-3.5 w-3.5" />
              {isZh ? "查看实时时间线" : "Open Live Timeline"}
            </Button>
          )}
        </div>
      )}

      {/* === UPPER SECTION: Data Filtering + Choose Download or Migrate === */}
      <section className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-cedar-ink">
              {isZh ? "数据筛选与异步导出配置" : "Filter Data & Launch Async Export"}
            </h2>
            <p className="text-xs text-cedar-muted">
              {isZh
                ? "先筛选项目数据，再选择导出为文件下载（Download）或迁移回归到数据集（Migrate）。提交后将进入下方导出任务列表异步执行。"
                : "Filter project records, choose Download or Migrate to Dataset, and queue an async task in the list below."}
            </p>
          </div>
          <Chip size="sm" variant="soft" color="accent">
            {isZh
              ? `命中 ${matchedCount} 条 · 已通过 ${acceptedCount} 条`
              : `${matchedCount} matched · ${acceptedCount} accepted`}
          </Chip>
        </div>

        {/* Step 1: Data Filter Bar */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
            <Input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder={isZh ? "关键词过滤样本 Key / 批次 / 人员..." : "Filter by sample key, batch, assignee..."}
              className="w-full pl-8"
            />
          </div>
          <CedarSelect
            size="sm"
            className="w-full"
            value={batchId}
            onChange={setBatchId}
            placeholder={isZh ? "全部批次 (All Batches)" : "All Batches"}
            options={batches.map(b => ({ value: b.batch_id, label: b.batch_name }))}
          />
          <CedarSelect
            size="sm"
            className="w-full"
            value={statusFilter}
            onChange={v => setStatusFilter(v as typeof statusFilter)}
            options={[
              { value: "accepted", label: isZh ? "仅已审核通过 (Accepted)" : "Accepted Only" },
              { value: "completed", label: isZh ? "已提交 (Completed)" : "Completed" },
              { value: "in_progress", label: isZh ? "进行中 (In Progress)" : "In Progress" },
              { value: "returned", label: isZh ? "已退回 (Returned)" : "Returned" },
              { value: "all", label: isZh ? "全部状态 (All)" : "All Statuses" },
            ]}
          />
        </div>

        {/* Step 2: Choose Download vs Migrate */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <button
            type="button"
            onClick={() => setMode(PROJECT_EXPORT_MODES.DOWNLOAD)}
            className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-all ${
              mode === PROJECT_EXPORT_MODES.DOWNLOAD
                ? "border-cedar-primary bg-cedar-primary-soft/60 shadow-xs"
                : "border-cedar-border bg-cedar-bg hover:border-cedar-field-border-hover"
            }`}
          >
            <div
              className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                mode === PROJECT_EXPORT_MODES.DOWNLOAD
                  ? "bg-cedar-primary text-white"
                  : "bg-white text-cedar-muted border border-cedar-border"
              }`}
            >
              <FileSpreadsheet className="h-4 w-4" />
            </div>
            <div className="space-y-0.5">
              <div className="text-xs font-bold text-cedar-ink">
                {isZh ? "下载 ZIP 压缩包 (Download)" : "Download ZIP Archive"}
              </div>
              <p className="text-[11px] text-cedar-muted">
                {isZh
                  ? "后台异步打包为 .zip（内含 JSONL/CSV 及可选音频等附件），生成后在下方任务列表最右侧点击下载。"
                  : "Build a .zip archive asynchronously (JSONL/CSV + optional audio/media attachments) and download below."}
              </p>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setMode(PROJECT_EXPORT_MODES.MIGRATE)}
            className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-all ${
              mode === PROJECT_EXPORT_MODES.MIGRATE
                ? "border-cedar-primary bg-cedar-primary-soft/60 shadow-xs"
                : "border-cedar-border bg-cedar-bg hover:border-cedar-field-border-hover"
            }`}
          >
            <div
              className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                mode === PROJECT_EXPORT_MODES.MIGRATE
                  ? "bg-cedar-primary text-white"
                  : "bg-white text-cedar-muted border border-cedar-border"
              }`}
            >
              <Database className="h-4 w-4" />
            </div>
            <div className="space-y-0.5">
              <div className="text-xs font-bold text-cedar-ink">
                {isZh ? "迁移到数据集 (Migrate)" : "Migrate to Dataset"}
              </div>
              <p className="text-[11px] text-cedar-muted">
                {isZh
                  ? "将筛选命中的已审核通过（Accepted）样本异步回归写入目标数据集，供版本发布与训练评估。"
                  : "Asynchronously regress accepted revisions into a target dataset for versioning and evaluation."}
              </p>
            </div>
          </button>
        </div>

        {/* Mode Options & Submit Row */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-cedar-separator pt-4">
          <div className="flex flex-wrap items-center gap-4">
            {mode === PROJECT_EXPORT_MODES.DOWNLOAD ? (
              <>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-cedar-muted">
                    {isZh ? "数据文件格式" : "Data Format"}:
                  </span>
                  <CedarSelect
                    size="sm"
                    className="min-w-[130px]"
                    value={exportFormat}
                    onChange={v => setExportFormat(v as "jsonl" | "csv")}
                    options={[
                      { value: "jsonl", label: "JSONL (ZIP)" },
                      { value: "csv", label: "CSV (ZIP)" },
                    ]}
                  />
                </div>
                <label className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-cedar-separator bg-cedar-bg px-3 py-1.5">
                  <Switch
                    isSelected={includeAttachments}
                    onChange={setIncludeAttachments}
                    aria-label={isZh ? "是否包含附件" : "Include attachments"}
                  />
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-cedar-ink">
                    <Paperclip className="h-3.5 w-3.5 text-cedar-primary" />
                    {isZh ? "包含附件（音频等媒体文件）" : "Include attachments (audio/media)"}
                  </span>
                </label>
              </>
            ) : (
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-cedar-muted">
                  {isZh ? "目标数据集" : "Target Dataset"}:
                </span>
                <CedarSelect
                  size="sm"
                  className="min-w-[220px]"
                  value={targetDatasetId}
                  onChange={setTargetDatasetId}
                  placeholder={isZh ? "选择目标数据集..." : "Select target dataset..."}
                  options={datasets.map(d => ({ value: d.id, label: d.name }))}
                />
              </div>
            )}
          </div>

          <Button
            size="sm"
            variant="primary"
            isDisabled={
              submitting || (mode === PROJECT_EXPORT_MODES.MIGRATE && !targetDatasetId)
            }
            onPress={() => void handleStartExport()}
          >
            {submitting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : mode === PROJECT_EXPORT_MODES.DOWNLOAD ? (
              <FileArchive className="h-3.5 w-3.5" />
            ) : (
              <Database className="h-3.5 w-3.5" />
            )}
            {mode === PROJECT_EXPORT_MODES.DOWNLOAD
              ? isZh
                ? `发起异步导出 (.zip)`
                : `Create ZIP Export Task`
              : isZh
                ? "发起异步迁移到数据集"
                : "Create Migration Task"}
          </Button>
        </div>
      </section>

      {/* === LOWER SECTION: Async Export Task List === */}
      <section className="rounded-2xl border border-cedar-border bg-cedar-surface overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-cedar-separator bg-cedar-surface-subtle px-5 py-3.5">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-bold text-cedar-ink">
              {isZh ? "导出任务列表 (Export Tasks)" : "Export Tasks"}
            </h3>
            <Chip size="sm" variant="soft">
              {visibleTasks.length}
            </Chip>
          </div>
          <div className="flex items-center gap-2">
            <Input
              aria-label={isZh ? "导出任务编号" : "Export task ID"}
              placeholder={isZh ? "按任务编号查找" : "Find by task ID"}
              className="w-36"
              value={taskSearch}
              onChange={event => setTaskSearch(event.target.value)}
            />
            <Button size="sm" variant="ghost" onPress={() => openTimeline(null)}>
              <Clock className="h-3.5 w-3.5" />
              {isZh ? "统一任务时间线" : "Async Timeline"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              isDisabled={loadingTasks}
              onPress={() => void loadTasks()}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingTasks ? "animate-spin" : ""}`} />
              {isZh ? "刷新" : "Refresh"}
            </Button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                <th className="w-px whitespace-nowrap px-4 py-3">ID</th>
                <th className="px-4 py-3 font-semibold">{isZh ? "任务类型与目标" : "Task & Target"}</th>
                <th className="px-4 py-3 font-semibold">{isZh ? "筛选条件" : "Filters"}</th>
                <th className="px-4 py-3 font-semibold">{isZh ? "创建者" : "Creator"}</th>
                <th className="px-4 py-3 font-semibold">{isZh ? "创建时间" : "Created At"}</th>
                <th className="px-4 py-3 font-semibold">{isZh ? "状态与进度" : "Status & Progress"}</th>
                <th className="px-4 py-3 font-semibold text-right">{isZh ? "操作 / 下载" : "Actions"}</th>
              </tr>
            </thead>
            <tbody>
              {visibleTasks.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-cedar-subtle">
                    {taskSearch.trim()
                      ? (isZh ? "没有匹配该编号的导出任务。" : "No matching export task ID.")
                      : isZh
                      ? "暂无导出任务。在上方配置筛选条件后选择 Download 或 Migrate 即可创建异步任务。"
                      : "No export tasks yet. Configure filters above and launch a Download or Migrate task."}
                  </td>
                </tr>
              ) : (
                visibleTasks.map(task => {
                  const liveJob = task.job_id ? jobsById.get(task.job_id) : undefined;
                  const liveProgress = liveJob ? liveJob.progress_percent : task.progress_percent;
                  const effectiveStatus: ExportStatus =
                    liveJob?.status === BACKGROUND_JOB_STATUSES.FAILED
                      ? EXPORT_STATUSES.FAILED
                      : liveJob?.status === BACKGROUND_JOB_STATUSES.RUNNING
                        ? EXPORT_STATUSES.RUNNING
                        : task.status;
                  const isDownload = task.mode === PROJECT_EXPORT_MODES.DOWNLOAD;
                  const isReady = effectiveStatus === EXPORT_STATUSES.READY;
                  const isFailed = effectiveStatus === EXPORT_STATUSES.FAILED;
                  const isActive =
                    effectiveStatus === EXPORT_STATUSES.PENDING ||
                    effectiveStatus === EXPORT_STATUSES.RUNNING;
                  const errorMsg = task.error_message || liveJob?.last_error_summary;

                  return (
                    <tr
                      key={task.id}
                      className="border-b border-cedar-separator last:border-b-0 hover:bg-cedar-surface-subtle transition-colors"
                    >
                      <td className="w-px whitespace-nowrap px-4 py-3"><RecordId value={task.id} displayId={task.display_id} locale={locale} /></td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <Chip
                            size="sm"
                            variant="soft"
                            color={isDownload ? "accent" : "success"}
                          >
                            {isDownload
                              ? isZh
                                ? "下载"
                                : "Download"
                              : isZh
                                ? "迁移"
                                : "Migrate"}
                          </Chip>
                          <span className="font-semibold text-cedar-ink">
                            {isDownload
                              ? task.filename || "export.zip"
                              : task.target_dataset_name || task.target_dataset_id?.slice(0, 8) || "Dataset"}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-cedar-muted">
                          {isDownload && task.export_format && (
                            <span>{task.export_format.toUpperCase()} · ZIP</span>
                          )}
                          {isDownload && (
                            <span>
                              ·{" "}
                              {task.include_attachments
                                ? isZh
                                  ? `含附件 (${task.attachment_count})`
                                  : `With attachments (${task.attachment_count})`
                                : isZh
                                  ? "不含附件"
                                  : "No attachments"}
                            </span>
                          )}
                          <span>
                            ·{" "}
                            {isReady
                              ? isZh
                                ? `共 ${task.row_count} 条记录`
                                : `${task.row_count} rows`
                              : isActive
                                ? isZh
                                  ? "后台处理中..."
                                  : "Processing..."
                                : isZh
                                  ? "执行失败"
                                  : "Failed"}
                          </span>
                        </div>
                      </td>

                      <td className="px-4 py-3 text-cedar-muted">
                        <div className="flex flex-wrap items-center gap-1">
                          <Chip size="sm" variant="soft">
                            {task.status_filter}
                          </Chip>
                          {task.batch_name && (
                            <Chip size="sm" variant="soft">
                              {task.batch_name}
                            </Chip>
                          )}
                          {task.search_query && (
                            <span className="font-mono text-[11px] text-cedar-subtle">
                              "{task.search_query}"
                            </span>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1.5 font-medium text-cedar-ink">
                          <User className="h-3.5 w-3.5 text-cedar-subtle" />
                          {task.created_by_username ?? "—"}
                        </span>
                      </td>

                      <td className="px-4 py-3 whitespace-nowrap text-cedar-muted">
                        {new Date(task.created_at).toLocaleString()}
                      </td>

                      <td className="px-4 py-3 min-w-[170px]">
                        <div className="space-y-1.5">
                          <div className="flex items-center gap-1.5">
                            <Chip size="sm" variant="soft" color={taskStatusColor(effectiveStatus)}>
                              {effectiveStatus}
                            </Chip>
                            <span className="font-mono text-[11px] text-cedar-muted">
                              {liveProgress}%
                            </span>
                          </div>
                          <div className="h-1.5 w-36 overflow-hidden rounded-full bg-cedar-surface-muted">
                            <div
                              className={`h-full rounded-full transition-all duration-300 ${
                                isFailed
                                  ? "bg-red-500"
                                  : isReady
                                    ? "bg-emerald-500"
                                    : "bg-cedar-primary"
                              }`}
                              style={{
                                width: `${Math.max(isActive ? 10 : 0, Math.min(100, liveProgress))}%`,
                              }}
                            />
                          </div>
                          {isFailed && errorMsg && (
                            <div
                              className="max-w-[220px] truncate text-[11px] text-red-600"
                              title={errorMsg}
                            >
                              {errorMsg}
                            </div>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          {task.job_id && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onPress={() => openTimeline(task.job_id)}
                            >
                              <Clock className="h-3.5 w-3.5" />
                              {isZh ? "时间线" : "Timeline"}
                            </Button>
                          )}

                          {isDownload ? (
                            <Button
                              size="sm"
                              variant={isReady ? "primary" : "secondary"}
                              isDisabled={!isReady || downloadingId === task.id}
                              onPress={() => void handleDownloadTask(task)}
                            >
                              {isActive || downloadingId === task.id ? (
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              ) : isFailed ? (
                                <AlertCircle className="h-3.5 w-3.5 text-red-500" />
                              ) : (
                                <Download className="h-3.5 w-3.5" />
                              )}
                              {isReady
                                ? isZh
                                  ? "下载"
                                  : "Download"
                                : isFailed
                                  ? isZh
                                    ? "失败"
                                    : "Failed"
                                  : isZh
                                    ? "生成中"
                                    : "Building"}
                            </Button>
                          ) : (
                            <div className="flex items-center gap-1.5">
                              {task.target_dataset_id && (
                                <a
                                  href={`/datasets?datasetId=${encodeURIComponent(task.target_dataset_id)}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-cedar-primary-soft/60 px-2.5 py-1.5 text-xs font-semibold text-cedar-primary-hover transition-colors hover:bg-cedar-primary-soft"
                                  title={isZh ? "在新标签页打开目标数据集" : "Open target dataset in new tab"}
                                >
                                  <ExternalLink className="h-3.5 w-3.5" />
                                  {isZh ? "查看数据集" : "Open Dataset"}
                                </a>
                              )}
                              <Button
                                size="sm"
                                variant="secondary"
                                isDisabled={!task.job_id}
                                onPress={() => openTimeline(task.job_id)}
                              >
                                {isActive ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : isFailed ? (
                                  <AlertCircle className="h-3.5 w-3.5 text-red-500" />
                                ) : (
                                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                                )}
                                {isReady
                                  ? isZh
                                    ? "已迁移"
                                    : "Migrated"
                                  : isFailed
                                    ? isZh
                                      ? "查看错误"
                                      : "View Error"
                                    : isZh
                                      ? "迁移中"
                                      : "Migrating"}
                              </Button>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
