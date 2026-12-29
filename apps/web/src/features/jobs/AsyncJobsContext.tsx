import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Button } from "@heroui/react";
import { AlertCircle, CheckCircle2, Clock, Download, X } from "lucide-react";
import {
  buildWorkspaceJobsWsUrl,
  fetchWorkspaceJobDetailApi,
  fetchWorkspaceJobsApi,
  withAttachmentDownload,
} from "../../core/api/jobs";
import { BACKGROUND_JOB_STATUSES, type Locale } from "../../core/enums";
import type { BackgroundJob, JobsWsMessage } from "../../core/types/jobs";
import { AsyncJobTimelineDrawer } from "./AsyncJobTimelineDrawer";

const ACTIVE_STATUSES = new Set<string>([
  BACKGROUND_JOB_STATUSES.AWAITING_DISPATCH,
  BACKGROUND_JOB_STATUSES.QUEUED,
  BACKGROUND_JOB_STATUSES.RUNNING,
  BACKGROUND_JOB_STATUSES.RETRY_WAIT,
]);

export interface JobToastItem {
  id: string;
  jobId: string;
  kind: "success" | "error";
  title: string;
  message: string;
  downloadUrl?: string;
  filename?: string;
}

interface AsyncJobsContextValue {
  jobs: BackgroundJob[];
  jobsById: Map<string, BackgroundJob>;
  activeCount: number;
  failedCount: number;
  connectionMode: "ws" | "polling" | "connecting";
  drawerOpen: boolean;
  selectedJobId: string | null;
  openTimeline: (jobId?: string | null) => void;
  closeTimeline: () => void;
  refreshJobs: () => Promise<void>;
  trackJob: (jobId: string) => void;
}

const AsyncJobsContext = createContext<AsyncJobsContextValue | null>(null);

export function useAsyncJobs(): AsyncJobsContextValue {
  const ctx = useContext(AsyncJobsContext);
  if (!ctx) {
    throw new Error("useAsyncJobs must be used inside AsyncJobsProvider");
  }
  return ctx;
}

interface AsyncJobsProviderProps {
  workspaceId: string | null;
  locale: Locale;
  children: ReactNode;
}

export function AsyncJobsProvider({ workspaceId, locale, children }: AsyncJobsProviderProps) {
  const isZh = locale === "zh-CN";
  const [jobs, setJobs] = useState<BackgroundJob[]>([]);
  const [connectionMode, setConnectionMode] = useState<"ws" | "polling" | "connecting">("connecting");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [toasts, setToasts] = useState<JobToastItem[]>([]);

  const prevStatusRef = useRef<Map<string, string>>(new Map());
  const trackedJobsRef = useRef<Set<string>>(new Set());
  const initializedRef = useRef(false);

  const dismissToast = useCallback((toastId: string) => {
    setToasts(prev => prev.filter(t => t.id !== toastId));
  }, []);

  const pushToast = useCallback(
    (item: JobToastItem) => {
      setToasts(prev => {
        if (prev.some(t => t.jobId === item.jobId && t.kind === item.kind)) return prev;
        return [item, ...prev].slice(0, 5);
      });
      if (item.kind === "success") {
        window.setTimeout(() => {
          setToasts(prev => prev.filter(t => t.id !== item.id));
        }, 9000);
      }
    },
    [],
  );

  const applyJobsSnapshot = useCallback(
    (incoming: BackgroundJob[]) => {
      const prevMap = prevStatusRef.current;

      if (initializedRef.current) {
        for (const job of incoming) {
          const prevStatus = prevMap.get(job.id);
          const wasTracked = trackedJobsRef.current.has(job.id);
          const transitionedFromActive = prevStatus !== undefined && ACTIVE_STATUSES.has(prevStatus);
          const newlyObservedTerminal = prevStatus === undefined && wasTracked;

          if (transitionedFromActive || newlyObservedTerminal) {
            if (job.status === BACKGROUND_JOB_STATUSES.SUCCEEDED) {
              trackedJobsRef.current.delete(job.id);
              const downloadUrl =
                typeof job.result_summary?.download_url === "string"
                  ? job.result_summary.download_url
                  : undefined;
              const filename =
                typeof job.result_summary?.filename === "string"
                  ? job.result_summary.filename
                  : undefined;
              pushToast({
                id: `${job.id}-ok-${Date.now()}`,
                jobId: job.id,
                kind: "success",
                title: job.title || job.task_name,
                message:
                  job.progress_message ||
                  (isZh ? "异步任务执行成功" : "Background task completed successfully"),
                downloadUrl,
                filename,
              });
            } else if (job.status === BACKGROUND_JOB_STATUSES.FAILED) {
              trackedJobsRef.current.delete(job.id);
              pushToast({
                id: `${job.id}-err-${Date.now()}`,
                jobId: job.id,
                kind: "error",
                title: job.title || job.task_name,
                message:
                  job.last_error_summary ||
                  job.progress_message ||
                  (isZh ? "异步任务执行失败，请查看时间线错误日志" : "Task failed; inspect error logs in timeline"),
              });
            }
          }
        }
      }

      const nextMap = new Map<string, string>();
      for (const j of incoming) {
        nextMap.set(j.id, j.status);
      }
      prevStatusRef.current = nextMap;
      initializedRef.current = true;
      setJobs(incoming);
    },
    [isZh, pushToast],
  );

  const refreshJobs = useCallback(async () => {
    if (!workspaceId) return;
    const res = await fetchWorkspaceJobsApi(workspaceId, { limit: 60 });
    if (res.ok) {
      applyJobsSnapshot(res.data);
    }
  }, [workspaceId, applyJobsSnapshot]);

  const trackJob = useCallback((jobId: string) => {
    trackedJobsRef.current.add(jobId);
  }, []);

  useEffect(() => {
    prevStatusRef.current = new Map();
    trackedJobsRef.current = new Set();
    initializedRef.current = false;
    setJobs([]);
    setToasts([]);

    if (!workspaceId) return;

    let closed = false;
    let socket: WebSocket | null = null;
    let pollTimer: number | null = null;
    let reconnectTimer: number | null = null;

    const startPolling = () => {
      if (closed || pollTimer !== null) return;
      setConnectionMode("polling");
      void refreshJobs();
      pollTimer = window.setInterval(() => {
        void refreshJobs();
      }, 2000);
    };

    const stopPolling = () => {
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const connectWs = () => {
      if (closed) return;
      setConnectionMode("connecting");
      try {
        const wsUrl = buildWorkspaceJobsWsUrl(workspaceId, { limit: 60 });
        socket = new WebSocket(wsUrl);

        socket.onopen = () => {
          if (closed) return;
          stopPolling();
          setConnectionMode("ws");
        };

        socket.onmessage = ev => {
          if (closed) return;
          try {
            const msg = JSON.parse(String(ev.data)) as JobsWsMessage;
            if (msg.type === "jobs_snapshot" && Array.isArray(msg.jobs)) {
              applyJobsSnapshot(msg.jobs);
            }
          } catch {
            // ignore malformed frames
          }
        };

        socket.onerror = () => {
          if (closed) return;
          startPolling();
        };

        socket.onclose = () => {
          if (closed) return;
          startPolling();
          reconnectTimer = window.setTimeout(() => {
            if (!closed) connectWs();
          }, 5000);
        };
      } catch {
        startPolling();
      }
    };

    connectWs();

    return () => {
      closed = true;
      stopPolling();
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (socket && socket.readyState <= WebSocket.OPEN) {
        socket.close();
      }
    };
  }, [workspaceId, applyJobsSnapshot, refreshJobs]);

  const jobsById = useMemo(() => new Map(jobs.map(j => [j.id, j])), [jobs]);
  const activeCount = useMemo(() => jobs.filter(j => ACTIVE_STATUSES.has(j.status)).length, [jobs]);
  const failedCount = useMemo(
    () => jobs.filter(j => j.status === BACKGROUND_JOB_STATUSES.FAILED).length,
    [jobs],
  );

  // A pinned job may predate the latest 60 jobs in the workspace stream.
  const [pinnedJob, setPinnedJob] = useState<{workspace: string; job: BackgroundJob} | null>(null);
  const missingJob = selectedJobId && selectedJobId !== "__none__" && !jobsById.has(selectedJobId) ? selectedJobId : null;
  useEffect(() => {
    setPinnedJob(null);
    if (!workspaceId || !drawerOpen || !missingJob) return;
    let live = true;
    void fetchWorkspaceJobDetailApi(workspaceId, missingJob).then(result => {
      if (live && result.ok && result.data.id === missingJob) {
        setPinnedJob({workspace: workspaceId, job: result.data});
      }
    });
    return () => { live = false; };
  }, [workspaceId, drawerOpen, missingJob]);
  const drawerJobs = pinnedJob && pinnedJob.workspace === workspaceId && pinnedJob.job.id === missingJob
    ? [pinnedJob.job, ...jobs] : jobs;

  const openTimeline = useCallback((jobId?: string | null) => {
    if (jobId) setSelectedJobId(jobId);
    setDrawerOpen(true);
  }, []);

  const closeTimeline = useCallback(() => {
    setDrawerOpen(false);
  }, []);

  const value = useMemo<AsyncJobsContextValue>(
    () => ({
      jobs,
      jobsById,
      activeCount,
      failedCount,
      connectionMode,
      drawerOpen,
      selectedJobId,
      openTimeline,
      closeTimeline,
      refreshJobs,
      trackJob,
    }),
    [
      jobs,
      jobsById,
      activeCount,
      failedCount,
      connectionMode,
      drawerOpen,
      selectedJobId,
      openTimeline,
      closeTimeline,
      refreshJobs,
      trackJob,
    ],
  );

  return (
    <AsyncJobsContext.Provider value={value}>
      {children}

      {/* Unified Async Task Timeline Drawer */}
      {workspaceId && (
        <AsyncJobTimelineDrawer
          open={drawerOpen}
          key={workspaceId + String(drawerOpen)}
          jobs={drawerJobs}
          selectedJobId={selectedJobId}
          connectionMode={connectionMode}
          locale={locale}
          onSelectJob={setSelectedJobId}
          onRefresh={() => void refreshJobs()}
          onClose={closeTimeline}
        />
      )}

      {/* Real-time Success & Error Toast Notifications */}
      {toasts.length > 0 && (
        <div
          aria-live="polite"
          className="fixed bottom-5 right-5 z-[60] flex w-full max-w-sm flex-col gap-2.5 pointer-events-none"
        >
          {toasts.map(toast => (
            <div
              key={toast.id}
              className={`pointer-events-auto rounded-2xl border p-4 shadow-lg backdrop-blur-sm transition-all ${
                toast.kind === "success"
                  ? "border-emerald-200 bg-white/95 text-emerald-950"
                  : "border-red-200 bg-white/95 text-red-950"
              }`}
            >
              <div className="flex items-start gap-3">
                {toast.kind === "success" ? (
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                ) : (
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
                )}
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="text-xs font-bold leading-snug">{toast.title}</div>
                  <div className="text-xs text-cedar-muted break-words">{toast.message}</div>
                  <div className="flex flex-wrap items-center gap-2 pt-1.5">
                    {toast.kind === "success" && toast.downloadUrl && (
                      <a
                        href={withAttachmentDownload(toast.downloadUrl)}
                        download={toast.filename || true}
                      >
                        <Button size="sm" variant="primary">
                          <Download className="h-3.5 w-3.5" />
                          {isZh ? "立即下载" : "Download"}
                        </Button>
                      </a>
                    )}
                    <Button
                      size="sm"
                      variant="secondary"
                      onPress={() => {
                        openTimeline(toast.jobId);
                        dismissToast(toast.id);
                      }}
                    >
                      <Clock className="h-3.5 w-3.5" />
                      {toast.kind === "error"
                        ? isZh
                          ? "查看错误日志"
                          : "View Error Logs"
                        : isZh
                          ? "查看时间线"
                          : "View Timeline"}
                    </Button>
                  </div>
                </div>
                <button
                  type="button"
                  aria-label="Dismiss notification"
                  onClick={() => dismissToast(toast.id)}
                  className="rounded-lg p-1 text-cedar-subtle hover:bg-cedar-surface-muted hover:text-cedar-ink"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </AsyncJobsContext.Provider>
  );
}
