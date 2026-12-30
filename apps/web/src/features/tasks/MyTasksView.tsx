import { matchesDisplayId, RecordId } from "../../components/RecordId";
import { usePageLayer, useLocalLinks } from "../navigator/PageState";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Card, Chip, Input } from "@heroui/react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Clock,
  FolderKanban,
  Layers,
  Play,
  RotateCcw,
  Save,
  Search,
  Send,
  SkipForward,
  Unlock,
} from "lucide-react";
import { useDraftAutosave } from "./useDraftAutosave";
import { ModalDialog } from "../../components/ModalSheet";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import {
  claimNextAttempt,
  fetchMyClaimedTasks,
  fetchMyTaskProjects,
  openReserved,
  releaseRemainingClaims,
  renewAttemptLeaseApi,
  reportAttemptActivityApi,
  saveAttemptDraftApi,
  skipAttemptApi,
  submitAnnotationApi,
  submitReviewApi,
  type MyClaimedTask,
  type MyTaskBatchSummary,
  type MyTaskProject,
  type MyTaskStepSummary,
} from "../../core/api/workflow";
import { ACTIVITY_SIGNAL_TYPES, type ActivitySignalType, type Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { StepAttempt } from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";
import {
  AnnotationFormFields,
  serializeAnnotationPayload,
  type SchemaPropertyDef,
} from "./AnnotationFormFields";

interface MyTasksViewProps {
  workspaceId: string;
  locale: Locale;
}

interface ActiveQueueSelection {
  project: Pick<MyTaskProject, "project_name">;
  batch: Pick<MyTaskBatchSummary, "id" | "name" | "annotation_schema">;
  step: Pick<MyTaskStepSummary, "id" | "name">;
}

const INACTIVITY_THRESHOLD_MS = 180_000; // 3 minutes
const ACTIVITY_REPORT_THROTTLE_MS = 12_000;
const LEASE_RENEW_INTERVAL_MS = 120_000;

function stepKindMeta(kind: MyTaskStepSummary["kind"], isZh: boolean) {
  if (kind === "acceptance") {
    return {
      label: isZh ? "验收" : "Acceptance",
      actionLabel: isZh ? "开始验收" : "Start Acceptance",
      approveLabel: isZh ? "验收通过" : "Accept",
      color: "success" as const,
    };
  }
  if (kind === "review") {
    return {
      label: isZh ? "审核" : "Review",
      actionLabel: isZh ? "开始审核" : "Start Review",
      approveLabel: isZh ? "审核通过" : "Approve",
      color: "warning" as const,
    };
  }
  return {
    label: isZh ? "标注" : "Annotate",
    actionLabel: isZh ? "开始标注" : "Start Annotate",
    approveLabel: isZh ? "提交" : "Submit",
    color: "accent" as const,
  };
}

function hydrateFormState(
  initial: Record<string, unknown>,
  annotationSchema: Record<string, unknown>,
): { values: Record<string, unknown>; rawJsonTexts: Record<string, string> } {
  const props = (annotationSchema?.properties ?? {}) as Record<string, SchemaPropertyDef>;
  const values: Record<string, unknown> = {};
  const rawJsonTexts: Record<string, string> = {};

  for (const [k, def] of Object.entries(props)) {
    const existing = initial[k];
    if (existing !== undefined) {
      values[k] = existing;
      if (def.type === "object" || (def.type === "array" && !def.items?.enum && !def.enum)) {
        rawJsonTexts[k] = typeof existing === "string" ? existing : JSON.stringify(existing, null, 2);
      }
    } else if (def.type === "boolean") {
      values[k] = false;
    } else if (def.type === "array") {
      values[k] = [];
    } else {
      values[k] = "";
    }
  }

  for (const [k, v] of Object.entries(initial)) {
    if (!(k in values)) {
      values[k] = v;
      if (v && typeof v === "object") {
        rawJsonTexts[k] = JSON.stringify(v, null, 2);
      }
    }
  }

  return { values, rawJsonTexts };
}

export function MyTasksView({ workspaceId, locale }: MyTasksViewProps) {
  const isZh = locale === "zh-CN";
  const [projects, setProjects] = useState<MyTaskProject[]>([]);
  const [claimedTasks, setClaimedTasks] = useState<MyClaimedTask[]>([]);
  const [expandedProjects, setExpandedProjects] = useState<Record<string, boolean>>({});
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 6;

  const [activeQueue, setActiveQueue] = useState<ActiveQueueSelection | null>(null);
  const [activeAttempt, setActiveAttempt] = useState<StepAttempt | null>(null);
  usePageLayer(activeAttempt ? {view:"annotation", object_id:activeAttempt.id} : { view:"task_queues" });
  const [reservedAttempts, setReservedAttempts] = useState<StepAttempt[]>([]);
  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [rawJsonTexts, setRawJsonTexts] = useState<Record<string, string>>({});
  const [jsonErrors, setJsonErrors] = useState<Record<string, string>>({});
  const [graphValue, setGraphValue] = useState<DialogueGraph | null>(null);
  const submitLock = useRef(false);
  const workbench = useRef<HTMLDivElement>(null);
  const [submitting, setSubmitting] = useState(false);
  const [returnReason, setReturnReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Skip dialog
  const [skipOpen, setSkipOpen] = useState(false);
  const [skipReason, setSkipReason] = useState("");

  // Active time tracking & inactivity confirmation state
  const [trackedSeconds, setTrackedSeconds] = useState(0);
  const [needsReadingConfirm, setNeedsReadingConfirm] = useState(false);
  const eventSeqRef = useRef(0);
  const lastInteractionAtRef = useRef<number>(Date.now());
  const lastReportAtRef = useRef<number>(Date.now());
  const pendingSignalRef = useRef<ActivitySignalType | null>(null);
  const audioActiveRef = useRef(false);
  const activeAttemptRef = useRef<StepAttempt | null>(null);

  useEffect(() => {
    activeAttemptRef.current = activeAttempt;
  }, [activeAttempt]);

  const loadQueues = useCallback(async () => {
    setError(null);
    const [res, claimedRes] = await Promise.all([
      fetchMyTaskProjects(workspaceId),
      fetchMyClaimedTasks(workspaceId),
    ]);
    if (res.ok) {
      setProjects(res.data);
      const pinned = new URLSearchParams(window.location.search).get("projectId");
      const position = res.data.findIndex(item=>item.project_id===pinned);
      if (position>=0) setPage(Math.floor(position / pageSize)+1);
      setExpandedProjects(prev => {
        if (Object.keys(prev).length > 0 || res.data.length === 0) return prev;
        return { [res.data[Math.max(position,0)].project_id]: true };
      });
    } else {
      setError(res.error?.message ?? "Failed to load task queues");
    }
    if (claimedRes.ok) {
      setClaimedTasks(claimedRes.data);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadQueues();
  }, [loadQueues]);

  const sendActivityReport = useCallback(
    async (
      signalType: ActivitySignalType,
      durationSeconds: number,
      activeAudioProgress = false,
    ) => {
      const attempt = activeAttemptRef.current;
      if (!attempt) return;
      eventSeqRef.current += 1;
      const clampedDuration = Math.max(0, Math.min(60, Math.round(durationSeconds)));
      const res = await reportAttemptActivityApi(workspaceId, attempt.id, {
        lease_generation: attempt.lease_generation,
        event_seq: eventSeqRef.current,
        activity_type: signalType,
        duration_seconds: clampedDuration,
        active_audio_progress: activeAudioProgress,
      });
      if (res.ok) {
        setTrackedSeconds(prev => prev + res.data.counted_seconds);
        if (res.data.needs_reading_confirm) {
          setNeedsReadingConfirm(true);
        }
        if (res.data.lease_expires_at) {
          setActiveAttempt(prev =>
            prev && prev.id === attempt.id
              ? { ...prev, lease_expires_at: res.data.lease_expires_at }
              : prev,
          );
        }
      }
    },
    [workspaceId],
  );

  const recordUserInteraction = useCallback((signal: ActivitySignalType, audioProgress = false) => {
    const now = Date.now();
    lastInteractionAtRef.current = now;
    pendingSignalRef.current = signal;
    if (audioProgress) audioActiveRef.current = true;
    setNeedsReadingConfirm(false);
  }, []);

  // Periodic throttled activity flush + 3-minute inactivity prompt
  useEffect(() => {
    if (!activeAttempt) return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      const idleMs = now - lastInteractionAtRef.current;
      if (idleMs >= INACTIVITY_THRESHOLD_MS) {
        setNeedsReadingConfirm(true);
        return;
      }
      const pendingSignal = pendingSignalRef.current;
      if (pendingSignal && now - lastReportAtRef.current >= ACTIVITY_REPORT_THROTTLE_MS) {
        const elapsedSec = Math.max(1, Math.min(60, Math.round((now - lastReportAtRef.current) / 1000)));
        const audioFlag = audioActiveRef.current;
        pendingSignalRef.current = null;
        audioActiveRef.current = false;
        lastReportAtRef.current = now;
        void sendActivityReport(pendingSignal, elapsedSec, audioFlag);
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [activeAttempt?.id, sendActivityReport]);

  // Automatic lease renewal while editing
  useEffect(() => {
    if (!activeAttempt) return;
    const attemptId = activeAttempt.id;
    const leaseGen = activeAttempt.lease_generation;
    const timer = window.setInterval(() => {
      void renewAttemptLeaseApi(workspaceId, attemptId, leaseGen).then(res => {
        if (res.ok) {
          setActiveAttempt(prev =>
            prev && prev.id === attemptId
              ? {
                  ...prev,
                  lease_generation: res.data.lease_generation,
                  lease_expires_at: res.data.lease_expires_at,
                }
              : prev,
          );
        }
      });
    }, LEASE_RENEW_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [workspaceId, activeAttempt?.id, activeAttempt?.lease_generation]);

  const taskQuery = search.trim().toLowerCase();
  const visibleClaims = claimedTasks.filter(item =>
    !taskQuery || matchesDisplayId(item.display_id, taskQuery) ||
    [item.project_name, item.batch_name, item.step_name, item.stable_sample_key].some(
      field => field.toLowerCase().includes(taskQuery),
    ),
  );

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      p =>
        matchesDisplayId(p.display_id, q) ||
        p.project_name.toLowerCase().includes(q) ||
        p.batches.some(
          b =>
            matchesDisplayId(b.display_id, q) ||
            b.name.toLowerCase().includes(q) ||
            b.template_name.toLowerCase().includes(q) ||
            b.steps.some(s => matchesDisplayId(s.display_id, q) || s.name.toLowerCase().includes(q)),
        ),
    );
  }, [projects, search]);

  const totalPages = Math.max(1, Math.ceil(filteredProjects.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const visibleProjects = filteredProjects.slice((safePage - 1) * pageSize, safePage * pageSize);

  useEffect(() => {
    const params=new URLSearchParams(window.location.search);
    const target=params.get("taskId") ?? params.get("projectId");
    if(!target) return;
    document.getElementById("queue-"+target)?.scrollIntoView({block:"center"});
  }, [claimedTasks, projects, safePage]);

  function toggleProject(projectId: string) {
    setExpandedProjects(prev => ({ ...prev, [projectId]: !prev[projectId] }));
  }

  function hydrateAttempt(attempt: StepAttempt, batchSchema: Record<string, unknown>) {
    setActiveAttempt(attempt);
    autosave.reset(attempt.draft?.version ?? 0, attempt.draft?.updated_at);
    setTrackedSeconds(0);
    setNeedsReadingConfirm(false);
    setJsonErrors({});
    eventSeqRef.current = 0;
    lastInteractionAtRef.current = Date.now();
    lastReportAtRef.current = Date.now();
    pendingSignalRef.current = null;
    audioActiveRef.current = false;

    const initial = (attempt.draft?.payload ?? attempt.input_revision_payload ?? {}) as Record<
      string,
      unknown
    >;
    if (initial && typeof initial === "object" && "graph" in initial && initial.graph) {
      setGraphValue(initial.graph as DialogueGraph);
      setFormValues({});
      setRawJsonTexts({});
    } else {
      setGraphValue(null);
      const hydrated = hydrateFormState(initial, batchSchema);
      setFormValues(hydrated.values);
      setRawJsonTexts(hydrated.rawJsonTexts);
    }
  }

  async function handleEnterAndClaim(queue: ActiveQueueSelection, count = 1) {
    setError(null);
    setNotice(null);
    setActiveQueue(queue);
    const res = await claimNextAttempt(
      workspaceId,
      queue.batch.id,
      queue.step.id,
      `task-claim-${Date.now()}`,
      count,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Unable to claim task");
      setActiveAttempt(null);
      setReservedAttempts([]);
      return;
    }
    if (!res.data || res.data.attempts.length === 0) {
      setActiveAttempt(null);
      setReservedAttempts([]);
      setNotice(isZh ? "该步骤队列暂无待处理任务。" : "No ready items remaining in this queue.");
      return;
    }
    const [first, ...rest] = res.data.attempts;
    setReservedAttempts(rest);
    if (first.status === "ready") {
      const opened = await openReserved(workspaceId, queue.batch.id, first.id);
      if (opened.ok) {
        hydrateAttempt(opened.data, queue.batch.annotation_schema);
      } else {
        hydrateAttempt(first, queue.batch.annotation_schema);
      }
    } else {
      hydrateAttempt(first, queue.batch.annotation_schema);
    }
    if (rest.length > 0) {
      setNotice(
        isZh
          ? `已批量领取 ${res.data.attempts.length} 条任务，正在处理第 1 条（其余 ${rest.length} 条在预留队列中）。`
          : `Batch claimed ${res.data.attempts.length} attempts; editing #1 (${rest.length} remaining in queue).`,
      );
    }
  }

  async function handleOpenClaimedTask(item: MyClaimedTask) {
    setError(null);
    setNotice(null);
    const proj = projects.find(p => p.project_id === item.project_id);
    const batch = proj?.batches.find(b => b.id === item.batch_id);
    const step = batch?.steps.find(s => s.id === item.step_id);

    const queue: ActiveQueueSelection = {
      project: proj ?? { project_name: item.project_name },
      batch: batch ?? { id: item.batch_id, name: item.batch_name, annotation_schema: item.annotation_schema },
      step: step ?? { id: item.step_id, name: item.step_name },
    };

    const res = await openReserved(workspaceId, item.batch_id, item.attempt_id);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to open claimed task");
      return;
    }
    setActiveQueue(queue);
    setReservedAttempts([]);
    hydrateAttempt(res.data, queue.batch.annotation_schema);
  }

  async function handleReleaseClaimedStep(batchId: string, stepId: string) {
    setError(null);
    const res = await releaseRemainingClaims(workspaceId, batchId, stepId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to release claimed tasks");
      return;
    }
    setNotice(
      isZh
        ? `已归还 ${res.data.released} 条预留任务至公共池。`
        : `Released ${res.data.released} reserved task(s) back to the queue.`,
    );
    await loadQueues();
  }

  async function handleOpenReservedAttempt(attempt: StepAttempt) {
    if (!activeQueue) return;
    if (!(await autosave.flush())) return;
    setError(null);
    const res = await openReserved(workspaceId, activeQueue.batch.id, attempt.id);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to open reserved attempt");
      return;
    }
    setReservedAttempts(prev => prev.filter(a => a.id !== attempt.id));
    hydrateAttempt(res.data, activeQueue.batch.annotation_schema);
  }

  async function handleReleaseRemaining() {
    if (!activeQueue) return;
    setError(null);
    const res = await releaseRemainingClaims(workspaceId, activeQueue.batch.id, activeQueue.step.id);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to release remaining reservations");
      return;
    }
    setReservedAttempts([]);
    setNotice(
      isZh
        ? `已归还剩余 ${res.data.released} 条预留任务至公共池。`
        : `Released ${res.data.released} remaining reserved attempt(s) back to the queue.`,
    );
    await loadQueues();
  }

  useLocalLinks(useMemo(() => {
    if (!activeAttempt || !activeQueue) return [];
    const schema = activeQueue.batch.annotation_schema;
    const required = Array.isArray(schema.required) ? schema.required.filter((k): k is string => typeof k === "string") : [];
    return [
      { label: isZh ? "当前要求" : "Requirements", visit: () => {
        const keys = required.join(", ") || (isZh ? "无" : "None");
        setNotice(activeQueue.step.name + (isZh ? " · 必填字段 " : " · Required fields ") + keys);
      }},
      ...(!graphValue && activeAttempt.step_kind === "annotate" ? [{
        label: isZh ? "检查缺项" : "Check required fields", visit: () => {
          const {payload, errors} = serializeAnnotationPayload(schema, formValues, rawJsonTexts);
          const missing = required.filter(k => {
            const v = payload[k];
            return v == null || (typeof v === "string" && !v.trim()) || (Array.isArray(v) && !v.length);
          });
          setJsonErrors(errors);
          setNotice(isZh ? `未填写 ${missing.length} 项，格式错误 ${Object.keys(errors).length} 项。` :
            `${missing.length} required values missing, ${Object.keys(errors).length} format errors.`);
        },
      }] : []),
      ...(activeAttempt.return_reason ? [{label:isZh ? "退回原因" : "Return reason",
        visit:()=>setNotice(activeAttempt.return_reason)}] : []),
    ];
  }, [activeAttempt, activeQueue, isZh, formValues, rawJsonTexts, graphValue]));

  function buildPayload(): { payload: Record<string, unknown>; valid: boolean } {
    if (graphValue) return { payload: { graph: graphValue }, valid: true };
    const { payload, errors } = serializeAnnotationPayload(
      activeQueue?.batch.annotation_schema ?? {},
      formValues,
      rawJsonTexts,
    );
    if (Object.keys(errors).length > 0) {
      setJsonErrors(prev => ({ ...prev, ...errors }));
      setError(
        isZh
          ? "存在无效的 JSON 字段，请先修正语法错误后再保存或提交。"
          : "Fix invalid JSON fields before saving or submitting.",
      );
      return { payload, valid: false };
    }
    return { payload, valid: true };
  }

  async function advanceToNextInQueue(queue: ActiveQueueSelection) {
    if (reservedAttempts.length > 0) {
      const next = reservedAttempts[0];
      const res = await openReserved(workspaceId, queue.batch.id, next.id);
      if (res.ok) {
        setReservedAttempts(prev => prev.slice(1));
        hydrateAttempt(res.data, queue.batch.annotation_schema);
        return;
      }
    }
    await handleEnterAndClaim(queue, 1);
  }

  const autosave = useDraftAutosave(async (expectedVersion, requestId) => {
    if (!activeAttempt) throw new Error(isZh ? "任务已关闭" : "Task closed");
    const built = buildPayload();
    if (!built.valid) throw new Error(isZh ? "请修正 JSON 格式后重试" : "Correct the JSON and retry");
    const res = await saveAttemptDraftApi(workspaceId, activeAttempt.id, built.payload,
      expectedVersion, activeAttempt.lease_generation, requestId);
    if (!res.ok) throw new Error(res.error?.message ?? (isZh ? "保存失败，请重试" : "Save failed. Retry."));
    return res.data;
  }, isZh ? "修改尚未保存。确定离开并放弃未保存的修改？" : "Leave and discard unsaved changes?");

  async function handleSubmit() {
    if (!activeAttempt || !activeQueue || submitLock.current) return;
    submitLock.current = true;
    setSubmitting(true);
    try {
      if (await autosave.flush()) await submitCurrent(activeAttempt, activeQueue);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  async function submitCurrent(activeAttempt: StepAttempt, activeQueue: ActiveQueueSelection) {
    setError(null);
    const built = buildPayload();
    if (!built.valid) return;
    // Flush any pending active time before submit
    if (pendingSignalRef.current) {
      const elapsed = Math.max(1, Math.min(60, Math.round((Date.now() - lastReportAtRef.current) / 1000)));
      await sendActivityReport(pendingSignalRef.current, elapsed, audioActiveRef.current);
      pendingSignalRef.current = null;
      audioActiveRef.current = false;
    }
    const res = await submitAnnotationApi(
      workspaceId,
      activeAttempt.id,
      built.payload,
      activeAttempt.lease_generation,
      autosave.version() || null,
      `sub-${Date.now()}`,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Submit failed");
      return;
    }
    await advanceToNextInQueue(activeQueue);
    await loadQueues();
  }

  async function handleReview(approved: boolean) {
    if (!activeAttempt || !activeQueue) return;
    setError(null);
    const res = await submitReviewApi(
      workspaceId,
      activeAttempt.id,
      approved,
      activeAttempt.lease_generation,
      `rev-${Date.now()}`,
      approved ? undefined : returnReason.trim() || "Needs revision",
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Review failed");
      return;
    }
    setReturnReason("");
    await advanceToNextInQueue(activeQueue);
    await loadQueues();
  }

  async function handleConfirmSkip() {
    if (!activeAttempt || !activeQueue) return;
    if (!(await autosave.flush())) return;
    setError(null);
    const res = await skipAttemptApi(workspaceId, activeAttempt.id, {
      lease_generation: activeAttempt.lease_generation,
      reason: skipReason.trim(),
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to skip attempt");
      return;
    }
    setSkipOpen(false);
    setSkipReason("");
    setNotice(
      isZh
        ? `已跳过样本 ${activeAttempt.stable_sample_key}，正在领取下一条...`
        : `Skipped ${activeAttempt.stable_sample_key}, claiming next item...`,
    );
    await advanceToNextInQueue(activeQueue);
    await loadQueues();
  }

  async function handleConfirmReading() {
    lastInteractionAtRef.current = Date.now();
    lastReportAtRef.current = Date.now();
    setNeedsReadingConfirm(false);
    await sendActivityReport(ACTIVITY_SIGNAL_TYPES.READING_CONFIRM, 5, false);
  }

  // Active Focus Workbench for the selected task step
  if (activeQueue && activeAttempt) {
    const isGateStep = activeAttempt.step_kind === "review" || activeAttempt.step_kind === "acceptance";
    const meta = stepKindMeta(activeAttempt.step_kind, isZh);

    return (
      <div
        ref={workbench}
        className="space-y-5"
        onKeyDown={event => {
          if (isGateStep || event.repeat || event.nativeEvent.isComposing || !(event.ctrlKey || event.metaKey)) return;
          if (event.key === "Enter") { event.preventDefault(); void handleSubmit(); }
          if (event.altKey && event.code === "ArrowLeft") {
            const audio = Array.from(workbench.current?.querySelectorAll("audio") ?? []);
            const player = audio.find(a => !a.paused) ?? audio[0];
            if (player) { event.preventDefault(); player.currentTime = Math.max(0, player.currentTime - 5); }
          }
        }}
        onClick={() => recordUserInteraction(ACTIVITY_SIGNAL_TYPES.HEARTBEAT, false)}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                if (!autosave.canLeave()) return;
                autosave.reset(0);
                setActiveQueue(null);
                setActiveAttempt(null);
                setReservedAttempts([]);
                void loadQueues();
              }}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {isZh ? "返回我的任务" : "Back to My Tasks"}
            </Button>
            <div>
              <div className="text-sm font-bold text-cedar-ink">
                {activeQueue.project.project_name} · {activeQueue.batch.name}
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-xs text-cedar-muted">
                <span>{activeQueue.step.name}</span>
                <Chip size="sm" variant="soft" color={meta.color}>
                  {meta.label}
                </Chip>
                <Chip size="sm" variant="soft">
                  <Clock className="mr-1 inline h-3 w-3" />
                  {isZh ? `已计时 ${trackedSeconds}s` : `Active ${trackedSeconds}s`}
                </Chip>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="ghost" onPress={() => setSkipOpen(true)}>
              <SkipForward className="h-3.5 w-3.5" />
              {isZh ? "跳过此条" : "Skip"}
            </Button>
            {!isGateStep && (
              <>
                <span role="status" className="text-xs">
                  {autosave.status === "dirty" && (isZh ? "尚未保存" : "Unsaved changes")}
                  {autosave.status === "saving" && (isZh ? "保存中…" : "Saving…")}
                  {autosave.status === "saved" && (isZh ? "已保存于 " : "Saved at ") + new Date(autosave.savedAt).toLocaleTimeString()}
                  {autosave.status === "error" && autosave.failure}
                </span>
                <Button size="sm" variant="secondary" isDisabled={submitting || autosave.status === "saving"} onPress={() => void autosave.flush()}>
                  <Save className="h-3.5 w-3.5" />
                  {autosave.status === "error" ? (isZh ? "重试保存" : "Retry save") : (isZh ? "保存草稿" : "Save draft")}
                </Button>
                <Button size="sm" variant="primary" aria-keyshortcuts="Control+Enter Meta+Enter" isDisabled={submitting} onPress={() => void handleSubmit()}>
                  <Send className="h-3.5 w-3.5" />
                  {isZh ? "提交并继续下一条" : "Submit & Next"}
                </Button>
              </>
            )}
          </div>
        </div>

        {/* Batch Reserved Queue Strip */}
        {reservedAttempts.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-indigo-900">
                <Layers className="mr-1 inline h-3.5 w-3.5" />
                {isZh ? `预留队列 (${reservedAttempts.length})` : `Reserved Queue (${reservedAttempts.length})`}:
              </span>
              {reservedAttempts.map(item => (
                <div key={item.id} className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => void handleOpenReservedAttempt(item)}
                    className="rounded-lg border border-indigo-200 bg-white px-2.5 py-1 font-mono text-[11px] font-medium text-indigo-800 hover:border-indigo-400 hover:bg-indigo-50"
                  >
                    {item.stable_sample_key}
                  </button>
                  <RecordId value={item.id} displayId={item.display_id} locale={locale} />
                </div>
              ))}
            </div>
            <Button size="sm" variant="secondary" onPress={() => void handleReleaseRemaining()}>
              <Unlock className="h-3.5 w-3.5" />
              {isZh ? "归还剩余预留" : "Release Remaining"}
            </Button>
          </div>
        )}

        {/* 3-Minute Inactivity Confirmation Banner */}
        {needsReadingConfirm && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
              <span>
                {isZh
                  ? "检测到已超过 3 分钟无交互操作，工时计时已暂停。若仍在阅读或听取长音频，请点击确认继续计时。"
                  : "No interaction detected for 3 minutes. Active time tracking is paused — confirm if you are still reading/listening."}
              </span>
            </div>
            <Button size="sm" variant="primary" onPress={() => void handleConfirmReading()}>
              {isZh ? "确认仍在处理" : "I'm Still Working"}
            </Button>
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}
        {notice && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
            {notice}
          </div>
        )}

        <Card className="rounded-2xl border border-cedar-border bg-white p-2 shadow-sm">
          <Card.Header className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator px-5 py-3.5">
            <div className="flex flex-wrap items-center gap-2">
              <Chip size="sm" variant="soft" color="accent">
                {activeAttempt.stable_sample_key}
              </Chip>
              <RecordId value={activeAttempt.id} displayId={activeAttempt.display_id} locale={locale} />
              <Chip size="sm" variant="soft">
                Round {activeAttempt.round}
              </Chip>
              {activeAttempt.return_reason && (
                <Chip size="sm" variant="soft" color="warning">
                  {isZh ? `退回原因：${activeAttempt.return_reason}` : `Returned: ${activeAttempt.return_reason}`}
                </Chip>
              )}
            </div>
            {activeAttempt.lease_expires_at && (
              <span className="font-mono text-[11px] text-cedar-subtle">
                {isZh ? "租约自动续期 · 截止 " : "Auto-renew lease · until "}
                {new Date(activeAttempt.lease_expires_at).toLocaleTimeString()}
              </span>
            )}
          </Card.Header>
          <Card.Content className="space-y-5 p-5">
            {Object.keys(activeAttempt.input_payload).length > 0 && (
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-4 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "输入样本内容" : "Input Sample"}
                </div>
                <StructuredFields
                  data={activeAttempt.input_payload}
                  locale={locale}
                  onAudioPlay={() => recordUserInteraction(ACTIVITY_SIGNAL_TYPES.AUDIO_PLAYBACK, true)}
                />
              </div>
            )}

            {graphValue ? (
              <DialogueGraphEditor
                graph={graphValue}
                onChange={nextGraph => {
                  autosave.edited();
                  setGraphValue(nextGraph);
                  recordUserInteraction(ACTIVITY_SIGNAL_TYPES.EDIT, false);
                }}
                locale={locale}
                readOnly={isGateStep || submitting}
              />
            ) : (
              <AnnotationFormFields
                annotationSchema={activeQueue.batch.annotation_schema}
                values={formValues}
                rawJsonTexts={rawJsonTexts}
                jsonErrors={jsonErrors}
                readOnly={isGateStep || submitting}
                locale={locale}
                onValueChange={(key, value, signal) => {
                  autosave.edited();
                  setFormValues(prev => ({ ...prev, [key]: value }));
                  recordUserInteraction(signal, false);
                }}
                onJsonTextChange={(key, text, parsed, err) => {
                  autosave.edited();
                  setRawJsonTexts(prev => ({ ...prev, [key]: text }));
                  if (parsed !== undefined) {
                    setFormValues(prev => ({ ...prev, [key]: parsed }));
                  }
                  setJsonErrors(prev => {
                    const next = { ...prev };
                    if (err) next[key] = err;
                    else delete next[key];
                    return next;
                  });
                  recordUserInteraction(ACTIVITY_SIGNAL_TYPES.EDIT, false);
                }}
              />
            )}

            {isGateStep && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-bg p-4">
                <Input
                  value={returnReason}
                  onChange={e => setReturnReason(e.target.value)}
                  placeholder={isZh ? "退回返工原因（如需退回）..." : "Return reason (if rejecting)..."}
                  className="flex-1 min-w-[240px]"
                />
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="danger-soft" onPress={() => void handleReview(false)}>
                    <RotateCcw className="h-3.5 w-3.5" />
                    {isZh ? "退回返工" : "Return"}
                  </Button>
                  <Button size="sm" variant="primary" onPress={() => void handleReview(true)}>
                    <Check className="h-3.5 w-3.5" />
                    {meta.approveLabel}
                  </Button>
                </div>
              </div>
            )}
          </Card.Content>
        </Card>

        <ModalDialog
          open={skipOpen}
          title={isZh ? "跳过当前任务" : "Skip Current Attempt"}
          subtitle={
            isZh
              ? "跳过后该样本将进入冷却期并放回队列，供其他成员领取。"
              : "Skipping releases this attempt back to the queue with a short cooldown."
          }
          onClose={() => setSkipOpen(false)}
          footer={
            <>
              <Button size="sm" variant="ghost" onPress={() => setSkipOpen(false)}>
                {isZh ? "取消" : "Cancel"}
              </Button>
              <Button size="sm" variant="primary" onPress={() => void handleConfirmSkip()}>
                <SkipForward className="h-3.5 w-3.5" />
                {isZh ? "确认跳过" : "Confirm Skip"}
              </Button>
            </>
          }
        >
          <div className="space-y-2">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "跳过原因（可选）" : "Skip Reason (optional)"}
            </label>
            <Input
              value={skipReason}
              onChange={e => setSkipReason(e.target.value)}
              placeholder={isZh ? "例如：音频语种不熟悉 / 稍后处理" : "e.g. Unfamiliar dialect / defer"}
              className="w-full"
            />
          </div>
        </ModalDialog>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold tracking-tight text-cedar-ink">
            <ClipboardList className="h-5 w-5 text-cedar-primary" />
            {isZh ? "我的任务 (Tasks)" : "My Tasks"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "按项目聚合展示参与的标注、审核与验收队列；点击项目展开各批次与步骤的实时数据进度。"
              : "Grouped by project. Expand any project to inspect batch & step progress across Annotate, Review, and Acceptance."}
          </p>
        </div>
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8e8aa6]" />
          <Input
            className="w-full pl-9"
            placeholder={isZh ? "搜索任务编号、项目、批次或步骤..." : "Search task ID, project, batch, or step..."}
            value={search}
            onChange={e => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
          {notice}
        </div>
      )}

      {/* Persistent My Claimed Tasks (In-Progress Leases + Active Reservations) */}
      {visibleClaims.length > 0 && (
        <div className="rounded-2xl border border-indigo-200 bg-white p-4 shadow-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-cedar-primary" />
              <h2 className="text-sm font-bold text-cedar-ink">
                {isZh ? `我已领取的任务 (${visibleClaims.length})` : `My Claimed Tasks (${visibleClaims.length})`}
              </h2>
              <span className="text-xs text-cedar-muted">
                {isZh ? "点击任意一条直接进入标注或审核" : "Click any item to resume annotating or reviewing"}
              </span>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 xl:grid-cols-3">
            {visibleClaims.map(item => {
              const isInProg = item.claim_state === "in_progress";
              return (
                <div
                  key={item.attempt_id}
                  id={"queue-"+item.attempt_id}
                  style={new URLSearchParams(window.location.search).get("taskId")===item.attempt_id?{outline:"2px solid #7952db"}:undefined}
                  className="flex items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-surface-subtle px-3.5 py-2.5 transition-colors hover:border-cedar-primary/50"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate font-mono text-xs font-bold text-cedar-ink">
                        {item.stable_sample_key}
                      </span>
                      <RecordId value={item.attempt_id} displayId={item.display_id} locale={locale} />
                      <Chip size="sm" variant="soft" color={isInProg ? "warning" : "accent"}>
                        {isInProg
                          ? isZh ? "进行中" : "In Progress"
                          : isZh ? "已预留" : "Reserved"}
                      </Chip>
                    </div>
                    <div className="truncate text-[11px] text-cedar-muted">
                      {item.project_name} · {item.batch_name} · {item.step_name} (R{item.round})
                    </div>
                    {item.expires_at && (
                      <div className="flex items-center gap-1 text-[10px] text-cedar-subtle">
                        <Clock className="h-3 w-3" />
                        {isZh ? "有效期至" : "Expires"} {new Date(item.expires_at).toLocaleTimeString()}
                      </div>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {!isInProg && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onPress={() => void handleReleaseClaimedStep(item.batch_id, item.step_id)}
                      >
                        <Unlock className="h-3.5 w-3.5" />
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="primary"
                      onPress={() => void handleOpenClaimedTask(item)}
                    >
                      <Play className="h-3.5 w-3.5" />
                      {item.step_kind === "annotate"
                        ? isZh ? "继续标注" : "Annotate"
                        : item.step_kind === "review"
                          ? isZh ? "继续审核" : "Review"
                          : isZh ? "继续验收" : "Accept"}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {visibleProjects.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[#dcd8ec] bg-white px-6 py-12 text-center">
          <div className="text-sm font-semibold text-cedar-ink">
            {isZh ? "暂无分配给你的项目任务" : "No assigned projects yet"}
          </div>
          <p className="mt-1 text-xs text-cedar-muted">
            {isZh
              ? "你或所在人员组被分配到工作流步骤后，任务队列会显示在这里。"
              : "Your queues appear when you or your group are assigned to a workflow step."}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {visibleProjects.map(project => {
            const isExpanded = Boolean(expandedProjects[project.project_id]);
            const allSteps = project.batches.flatMap(b => b.steps);
            const totalReady = allSteps.reduce((acc, s) => acc + s.ready_count, 0);
            const totalInProg = allSteps.reduce((acc, s) => acc + s.in_progress_count, 0);
            const totalDone = allSteps.reduce((acc, s) => acc + s.completed_count, 0);

            return (
              <div
                key={project.project_id}
                id={"queue-"+project.project_id}
                className="overflow-hidden rounded-2xl border border-[#e7e4f3] bg-white shadow-xs transition-all"
              >
                {/* Level 1: Project Header Row */}
                <div className="flex items-center gap-1 pr-3">
                  <button
                    type="button"
                    onClick={() => toggleProject(project.project_id)}
                    className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-4 px-5 py-4 text-left hover:bg-[#faf9fc] transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#eef2ff] text-[#6366f1]">
                        {isExpanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <FolderKanban className="h-4 w-4 text-[#6366f1] shrink-0" />
                          <span className="truncate font-semibold text-[#1e1b2e]">{project.project_name}</span>
                        </div>
                        <div className="mt-0.5 text-xs text-[#64607a]">
                          {project.batches.length} {isZh ? "个批次" : "batches"} · {allSteps.length}{" "}
                          {isZh ? "个任务步骤" : "steps"}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Chip size="sm" variant="soft" color={totalReady > 0 ? "accent" : "default"}>
                        {isZh ? `待领取 ${totalReady}` : `Ready ${totalReady}`}
                      </Chip>
                      {totalInProg > 0 && (
                        <Chip size="sm" variant="soft" color="warning">
                          {isZh ? `进行中 ${totalInProg}` : `In Progress ${totalInProg}`}
                        </Chip>
                      )}
                      <Chip size="sm" variant="soft" color="success">
                        {isZh ? `已完成 ${totalDone}` : `Done ${totalDone}`}
                      </Chip>
                    </div>
                  </button>
                  <RecordId value={project.project_id} displayId={project.display_id} locale={locale} />
                </div>

                {/* Level 2: Expanded Batches & Per-Step Progress List */}
                {isExpanded && (
                  <div className="divide-y divide-[#f0eef7] border-t border-[#eceaf4] bg-[#fcfbfe]">
                    {project.batches.length === 0 ? (
                      <div className="px-6 py-4 text-xs text-[#8e8aa6]">
                        {isZh ? "该项目下暂无批次" : "No batches in this project yet"}
                      </div>
                    ) : (
                      project.batches.map(batch => (
                        <div key={batch.id} className="px-5 py-3.5 space-y-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-semibold text-[#1e1b2e]">{batch.name}</span>
                              <RecordId value={batch.id} displayId={batch.display_id} locale={locale} />
                              <Chip size="sm" variant="soft">
                                {batch.template_name}
                              </Chip>
                            </div>
                            <span className="text-xs text-[#64607a] tabular-nums">
                              {isZh ? `批次样本总数：${batch.total_items}` : `Total samples: ${batch.total_items}`}
                            </span>
                          </div>

                          <div className="space-y-2">
                            {batch.steps.map(step => {
                              const meta = stepKindMeta(step.kind, isZh);
                              const denom = Math.max(
                                step.total_count,
                                step.completed_count + step.in_progress_count + step.ready_count,
                                1,
                              );
                              const donePct = Math.min(100, Math.round((step.completed_count / denom) * 100));
                              const progPct = Math.min(
                                100 - donePct,
                                Math.round((step.in_progress_count / denom) * 100),
                              );
                              const readyPct = Math.min(
                                100 - donePct - progPct,
                                Math.round((step.ready_count / denom) * 100),
                              );
                              const hasWork = step.ready_count > 0 || step.in_progress_count > 0;

                              return (
                                <div
                                  key={step.id}
                                  className="grid grid-cols-1 items-center gap-4 rounded-xl border border-[#eceaf4] bg-white px-4 py-3 lg:grid-cols-[260px_minmax(0,1fr)_270px]"
                                >
                                  <div className="flex items-center gap-2.5 min-w-0">
                                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#f3f1f8] text-xs font-semibold text-[#64607a]">
                                      {step.step_order}
                                    </span>
                                    <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                                      <span className="truncate text-sm font-medium text-[#1e1b2e]" title={step.name}>
                                        {step.name}
                                      </span>
                                      <Chip size="sm" variant="soft" color={meta.color} className="shrink-0">
                                        {meta.label}
                                      </Chip>
                                      <RecordId value={step.id} displayId={step.display_id} locale={locale} />
                                    </div>
                                  </div>

                                  <div className="w-full min-w-0 space-y-1.5">
                                    <div className="flex h-2 w-full overflow-hidden rounded-full bg-[#f1eff8]">
                                      {donePct > 0 && (
                                        <div
                                          style={{ width: `${donePct}%` }}
                                          className="bg-emerald-500 transition-all"
                                        />
                                      )}
                                      {progPct > 0 && (
                                        <div
                                          style={{ width: `${progPct}%` }}
                                          className="bg-amber-400 transition-all"
                                        />
                                      )}
                                      {readyPct > 0 && (
                                        <div
                                          style={{ width: `${readyPct}%` }}
                                          className="bg-[#6366f1] transition-all"
                                        />
                                      )}
                                    </div>
                                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[#64607a] tabular-nums">
                                      <span className="inline-flex items-center gap-1">
                                        <span className="h-2 w-2 rounded-full bg-[#6366f1]" />
                                        {isZh ? `待领取 ${step.ready_count}` : `Ready ${step.ready_count}`}
                                      </span>
                                      <span className="inline-flex items-center gap-1">
                                        <span className="h-2 w-2 rounded-full bg-amber-400" />
                                        {isZh ? `进行中 ${step.in_progress_count}` : `In Progress ${step.in_progress_count}`}
                                      </span>
                                      <span className="inline-flex items-center gap-1">
                                        <span className="h-2 w-2 rounded-full bg-emerald-500" />
                                        {isZh ? `已完成 ${step.completed_count}` : `Done ${step.completed_count}`}
                                      </span>
                                      {step.returned_count > 0 && (
                                        <span className="inline-flex items-center gap-1 text-rose-600">
                                          <span className="h-2 w-2 rounded-full bg-rose-400" />
                                          {isZh ? `已打回 ${step.returned_count}` : `Returned ${step.returned_count}`}
                                        </span>
                                      )}
                                      <span className="ml-auto font-medium text-[#1e1b2e]">
                                        {step.completed_count}/{step.total_count}
                                      </span>
                                    </div>
                                  </div>

                                  <div className="flex items-center justify-end gap-1.5 shrink-0">
                                    {step.claim_mode === "batch_reserve" && step.ready_count > 1 && (() => {
                                      const batchSize = Math.min(step.max_reserved_per_user ?? 5, step.ready_count);
                                      return (
                                        <Button
                                          size="sm"
                                          variant="secondary"
                                          onPress={() => void handleEnterAndClaim({ project, batch, step }, batchSize)}
                                        >
                                          <Layers className="h-3.5 w-3.5" />
                                          {isZh ? `批量领取 (${batchSize})` : `Batch Claim (${batchSize})`}
                                        </Button>
                                      );
                                    })()}
                                    <Button
                                      size="sm"
                                      variant={hasWork ? "primary" : "secondary"}
                                      onPress={() => void handleEnterAndClaim({ project, batch, step }, 1)}
                                    >
                                      <Play className="h-3.5 w-3.5" />
                                      {meta.actionLabel}
                                    </Button>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between pt-2 text-xs text-[#64607a]">
          <span>
            {isZh
              ? `共 ${filteredProjects.length} 个项目 · 第 ${safePage} / ${totalPages} 页`
              : `${filteredProjects.length} projects · Page ${safePage} of ${totalPages}`}
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              isDisabled={safePage <= 1}
              onPress={() => setPage(p => Math.max(1, p - 1))}
            >
              {isZh ? "上一页" : "Prev"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              isDisabled={safePage >= totalPages}
              onPress={() => setPage(p => Math.min(totalPages, p + 1))}
            >
              {isZh ? "下一页" : "Next"}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
