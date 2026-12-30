import { RecordId } from "../../components/RecordId";
import { usePageLayer } from "../navigator/PageState";
import { useMemo, useState } from "react";
import { Button, Chip } from "@heroui/react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  Info,
  Loader2,
  RefreshCw,
  User,
  X,
  XCircle,
} from "lucide-react";
import { withAttachmentDownload } from "../../core/api/jobs";
import {
  BACKGROUND_JOB_STATUSES,
  JOB_EVENT_LEVELS,
  type BackgroundJobStatus,
  type JobEventLevel,
  type Locale,
} from "../../core/enums";
import type { BackgroundJob } from "../../core/types/jobs";

interface AsyncJobTimelineDrawerProps {
  open: boolean;
  jobs: BackgroundJob[];
  selectedJobId: string | null;
  connectionMode: "ws" | "polling" | "connecting";
  locale: Locale;
  onSelectJob: (jobId: string | null) => void;
  onRefresh: () => void;
  onClose: () => void;
}

type StatusFilter = "all" | "active" | "succeeded" | "failed";

const ACTIVE_SET = new Set<BackgroundJobStatus>([
  BACKGROUND_JOB_STATUSES.AWAITING_DISPATCH,
  BACKGROUND_JOB_STATUSES.QUEUED,
  BACKGROUND_JOB_STATUSES.RUNNING,
  BACKGROUND_JOB_STATUSES.RETRY_WAIT,
]);

function jobStatusChipColor(
  status: BackgroundJobStatus,
): "success" | "warning" | "danger" | "accent" | "default" {
  if (status === BACKGROUND_JOB_STATUSES.SUCCEEDED) return "success";
  if (status === BACKGROUND_JOB_STATUSES.FAILED) return "danger";
  if (status === BACKGROUND_JOB_STATUSES.RUNNING) return "accent";
  if (status === BACKGROUND_JOB_STATUSES.RETRY_WAIT) return "warning";
  return "default";
}

function formatDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt) return "—";
  const s = Date.parse(startedAt);
  const e = finishedAt ? Date.parse(finishedAt) : Date.now();
  if (Number.isNaN(s) || Number.isNaN(e)) return "—";
  const sec = Math.max(0, (e - s) / 1000);
  if (sec < 1) return "<1s";
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const min = Math.floor(sec / 60);
  return `${min}m ${Math.round(sec % 60)}s`;
}

function levelBadgeStyle(level: JobEventLevel): { dot: string; text: string; bg: string } {
  switch (level) {
    case JOB_EVENT_LEVELS.SUCCESS:
      return { dot: "bg-emerald-500 border-emerald-200", text: "text-emerald-700", bg: "bg-emerald-50" };
    case JOB_EVENT_LEVELS.ERROR:
      return { dot: "bg-red-500 border-red-200", text: "text-red-700", bg: "bg-red-50" };
    case JOB_EVENT_LEVELS.WARNING:
      return { dot: "bg-amber-500 border-amber-200", text: "text-amber-700", bg: "bg-amber-50" };
    case JOB_EVENT_LEVELS.PROGRESS:
      return { dot: "bg-indigo-500 border-indigo-200", text: "text-indigo-700", bg: "bg-indigo-50" };
    default:
      return { dot: "bg-slate-400 border-slate-200", text: "text-slate-600", bg: "bg-slate-50" };
  }
}

function levelIcon(level: JobEventLevel) {
  switch (level) {
    case JOB_EVENT_LEVELS.SUCCESS:
      return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />;
    case JOB_EVENT_LEVELS.ERROR:
      return <XCircle className="h-3.5 w-3.5 text-red-600" />;
    case JOB_EVENT_LEVELS.WARNING:
      return <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />;
    case JOB_EVENT_LEVELS.PROGRESS:
      return <Activity className="h-3.5 w-3.5 text-indigo-600" />;
    default:
      return <Info className="h-3.5 w-3.5 text-slate-500" />;
  }
}

export function AsyncJobTimelineDrawer({
  open,
  jobs,
  selectedJobId,
  connectionMode,
  locale,
  onSelectJob,
  onRefresh,
  onClose,
}: AsyncJobTimelineDrawerProps) {
  const isZh = locale === "zh-CN";
  const [filter, setFilter] = useState<StatusFilter>("all");

  const counts = useMemo(
    () => ({
      all: jobs.length,
      active: jobs.filter(j => ACTIVE_SET.has(j.status)).length,
      succeeded: jobs.filter(j => j.status === BACKGROUND_JOB_STATUSES.SUCCEEDED).length,
      failed: jobs.filter(j => j.status === BACKGROUND_JOB_STATUSES.FAILED).length,
    }),
    [jobs],
  );

  const filteredJobs = useMemo(() => {
    if (filter === "active") return jobs.filter(j => ACTIVE_SET.has(j.status));
    if (filter === "succeeded") return jobs.filter(j => j.status === BACKGROUND_JOB_STATUSES.SUCCEEDED);
    if (filter === "failed") return jobs.filter(j => j.status === BACKGROUND_JOB_STATUSES.FAILED);
    return jobs;
  }, [jobs, filter]);

  const expanded = selectedJobId === null ? filteredJobs[0] : filteredJobs.find(job => job.id === selectedJobId);
  usePageLayer(open && expanded ? { view: "job", object_id: expanded.id } : null, undefined, 10);
  if (!open) return null;

  return (
    <div id="nav-timeline" className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[1px]">
      <div className="flex h-full w-full max-w-2xl flex-col bg-cedar-bg shadow-2xl border-l border-cedar-border">
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-cedar-border bg-white px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-cedar-primary-soft text-cedar-primary">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-cedar-ink">
                  {isZh ? "统一异步任务时间线" : "Async Task Timeline"}
                </h2>
                <Chip
                  size="sm"
                  variant="soft"
                  color={connectionMode === "ws" ? "success" : "default"}
                >
                  {connectionMode === "ws"
                    ? isZh
                      ? "实时连接"
                      : "Live"
                    : isZh
                      ? "轮询同步"
                      : "Polling"}
                </Chip>
              </div>
              <p className="text-[11px] text-cedar-muted">
                {isZh
                  ? "统一实时追踪所有导出、迁移与后台任务的进度、日志及错误详情"
                  : "Real-time completion progress, execution timeline, error logs, and alerts for all async tasks"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <Button isIconOnly size="sm" variant="ghost" aria-label="Refresh jobs" onPress={onRefresh}>
              <RefreshCw className="h-4 w-4 text-cedar-muted" />
            </Button>
            <Button isIconOnly size="sm" variant="ghost" aria-label="Close timeline" onPress={onClose}>
              <X className="h-4 w-4 text-cedar-muted" />
            </Button>
          </div>
        </div>

        {/* Status Filter Strip */}
        <div className="flex flex-wrap items-center gap-1.5 border-b border-cedar-separator bg-white px-5 py-2.5">
          {(
            [
              ["all", isZh ? "全部" : "All", counts.all],
              ["active", isZh ? "进行中" : "Active", counts.active],
              ["succeeded", isZh ? "已完成" : "Succeeded", counts.succeeded],
              ["failed", isZh ? "失败" : "Failed", counts.failed],
            ] as [StatusFilter, string, number][]
          ).map(([key, label, count]) => {
            const active = filter === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                  active
                    ? "bg-cedar-primary text-white"
                    : "bg-cedar-surface-muted text-cedar-muted hover:text-cedar-ink"
                }`}
              >
                {label} ({count})
              </button>
            );
          })}
        </div>

        {/* Job List + Expandable Vertical Timelines */}
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {filteredJobs.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-cedar-border bg-white py-14 text-center text-xs text-cedar-muted">
              {isZh ? "暂无匹配的异步任务记录" : "No async tasks match this filter"}
            </div>
          ) : (
            filteredJobs.map(job => {
              const isExpanded = selectedJobId === job.id || (selectedJobId === null && filteredJobs[0]?.id === job.id);
              const isActive = ACTIVE_SET.has(job.status);
              const isFailed = job.status === BACKGROUND_JOB_STATUSES.FAILED;
              const isSucceeded = job.status === BACKGROUND_JOB_STATUSES.SUCCEEDED;
              const downloadUrl =
                typeof job.result_summary?.download_url === "string"
                  ? job.result_summary.download_url
                  : null;
              const filename =
                typeof job.result_summary?.filename === "string" ? job.result_summary.filename : undefined;

              return (
                <div
                  key={job.id}
                  id={isExpanded ? "nav-target-" + job.id : undefined}
                  className={`rounded-2xl border bg-white transition-all overflow-hidden ${
                    isExpanded
                      ? "border-cedar-primary/50 shadow-sm"
                      : "border-cedar-border hover:border-cedar-field-border-hover"
                  }`}
                >
                  {/* Job Summary Row */}
                  <div className="flex items-center gap-1 pr-3">
                    <button
                      type="button"
                      onClick={() => onSelectJob(isExpanded ? "__none__" : job.id)}
                      className="flex min-w-0 flex-1 items-start justify-between gap-3 px-4 py-3.5 text-left"
                    >
                      <div className="flex items-start gap-2.5 min-w-0 flex-1">
                        <span className="mt-0.5 shrink-0">
                          {isActive ? (
                            <Loader2 className="h-4 w-4 animate-spin text-cedar-primary" />
                          ) : isSucceeded ? (
                            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                          ) : (
                            <AlertCircle className="h-4 w-4 text-red-600" />
                          )}
                        </span>
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-bold text-cedar-ink truncate">
                              {job.title || job.task_name}
                            </span>
                            <Chip size="sm" variant="soft" color={jobStatusChipColor(job.status)}>
                              {job.status}
                            </Chip>
                            <span className="font-mono text-[11px] font-semibold text-cedar-muted">
                              {job.progress_percent}%
                            </span>
                          </div>

                          {/* Progress Bar */}
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-cedar-surface-muted">
                            <div
                              className={`h-full rounded-full transition-all duration-300 ${
                                isFailed
                                  ? "bg-red-500"
                                  : isSucceeded
                                    ? "bg-emerald-500"
                                    : "bg-cedar-primary"
                              }`}
                              style={{ width: `${Math.max(isActive ? 8 : 0, Math.min(100, job.progress_percent))}%` }}
                            />
                          </div>

                          <div className="flex flex-wrap items-center gap-3 text-[11px] text-cedar-muted">
                            <span className="inline-flex items-center gap-1">
                              <User className="h-3 w-3" />
                              {job.actor_username ?? "system"}
                            </span>
                            <span className="inline-flex items-center gap-1">
                              <Clock className="h-3 w-3" />
                              {new Date(job.created_at).toLocaleString()}
                            </span>
                            <span>
                              {isZh ? "耗时" : "Duration"}: {formatDuration(job.started_at, job.finished_at)}
                            </span>
                          </div>
                        </div>
                      </div>

                      <span className="mt-1 shrink-0 text-cedar-subtle">
                        {isExpanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </span>
                    </button>
                    <RecordId value={job.id} displayId={job.display_id} locale={locale} />
                  </div>

                  {/* Expanded Timeline Details */}
                  {isExpanded && (
                    <div className="border-t border-cedar-separator bg-cedar-bg/60 px-4 py-3.5 space-y-3">
                      {/* Success Notice Banner */}
                      {isSucceeded && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-900">
                          <div className="flex items-center gap-2 min-w-0">
                            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                            <span className="font-medium break-words">
                              {job.progress_message || (isZh ? "任务已完成" : "Task completed successfully")}
                            </span>
                          </div>
                          {downloadUrl && (
                            <a href={withAttachmentDownload(downloadUrl)} download={filename || true}>
                              <Button size="sm" variant="primary">
                                <Download className="h-3.5 w-3.5" />
                                {isZh ? "下载产物" : "Download"}
                              </Button>
                            </a>
                          )}
                        </div>
                      )}

                      {/* Error Callout Box */}
                      {isFailed && (
                        <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-900 space-y-1">
                          <div className="flex items-center gap-1.5 font-bold text-red-700">
                            <XCircle className="h-4 w-4 shrink-0" />
                            <span>
                              {isZh ? "错误日志" : "Error Log"}
                              {job.last_error_code ? ` (${job.last_error_code})` : ""}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] break-words whitespace-pre-wrap">
                            {job.last_error_summary || job.progress_message}
                          </div>
                        </div>
                      )}

                      {/* Vertical Timeline */}
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                          {isZh ? `执行时间线与日志 (${job.events.length})` : `Execution Timeline (${job.events.length})`}
                        </div>

                        {job.events.length === 0 ? (
                          <div className="rounded-xl border border-dashed border-cedar-border bg-white px-3 py-4 text-center text-xs text-cedar-subtle">
                            {isZh ? "暂无详细事件日志" : "No timeline events recorded yet"}
                          </div>
                        ) : (
                          <div className="relative pl-5 space-y-2.5 before:absolute before:left-[7px] before:top-2 before:bottom-2 before:w-px before:bg-cedar-border">
                            {job.events.map(ev => {
                              const st = levelBadgeStyle(ev.level);
                              const hasDetails = ev.details && Object.keys(ev.details).length > 0;
                              return (
                                <div key={ev.id} className="relative rounded-xl border border-cedar-separator bg-white p-3 text-xs space-y-1">
                                  <span
                                    className={`absolute -left-[18px] top-3.5 h-3 w-3 rounded-full border-2 ${st.dot}`}
                                  />
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <div className="flex items-center gap-1.5">
                                      {levelIcon(ev.level)}
                                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${st.bg} ${st.text}`}>
                                        {ev.stage}
                                      </span>
                                      {ev.progress_percent !== null && (
                                        <span className="font-mono text-[10px] font-semibold text-cedar-muted">
                                          {ev.progress_percent}%
                                        </span>
                                      )}
                                    </div>
                                    <span className="font-mono text-[10px] text-cedar-subtle">
                                      {new Date(ev.created_at).toLocaleTimeString()}
                                    </span>
                                  </div>
                                  <div className="text-cedar-ink break-words">{ev.message}</div>
                                  {hasDetails && (
                                    <pre className="mt-1 overflow-x-auto rounded-lg bg-cedar-bg px-2.5 py-1.5 font-mono text-[10px] text-cedar-muted">
                                      {JSON.stringify(ev.details, null, 2)}
                                    </pre>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
