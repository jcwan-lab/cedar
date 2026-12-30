import { RecordId } from "../../components/RecordId";
import { usePageLayer } from "../navigator/PageState";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import {
  ArrowLeft,
  ArrowRight,
  Ban,
  BarChart3,
  Clock,
  Download,
  ExternalLink,
  Eye,
  FileCode2,
  FolderKanban,
  Layers,
  ListChecks,
  Pencil,
  Plus,
  Search,
  Upload,
  UserCheck,
  Users,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import type { WorkspaceGroupRecord } from "../../core/api/acl";
import {
  assignAttemptApi,
  cancelWorkItemApi,
  fetchProjectDetailsApi,
  fetchProjectMetricsApi,
  fetchProjectOverviewApi,
  updateBatchStepApi,
  updateProjectApi,
  type ProjectDataDetailRow,
  type ProjectDetails,
  type ProjectMetrics,
  type ProjectOverview,
  type Participant,
  type StepAssignment,
  setBatchReviewersApi,
  type ProjectTaskDetailRow,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { ProjectSummary } from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";
import { BatchImportModal } from "./BatchImportModal";
import { StepParticipants, eligibleMembers } from "./StepParticipants";
import { ProjectExportPanel } from "./ProjectExportPanel";

interface ProjectManagementDetailViewProps {
  workspaceId: string;
  project: ProjectSummary;
  locale: Locale;
  members: Participant[];
  groups: WorkspaceGroupRecord[];
  isWorkspaceAdmin: boolean;
  onConfigureBatch: (id: string) => void;
  onBack: () => void;
  onOpenNewBatch: () => void;
  onProjectUpdated?: (project: ProjectSummary) => void;
}

type ManagementTab = "overview" | "details" | "metrics" | "export" | "members";
type DetailsMode = "tasks" | "data";

function formatWorkSeconds(sec: number): string {
  if (sec <= 0) return "0s";
  if (sec < 60) return `${sec}s`;
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  if (mins < 60) return `${mins}m ${rem}s`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ${mins % 60}m`;
}

function statusChipColor(status: string): "success" | "warning" | "danger" | "accent" | "default" {
  if (status === "accepted" || status === "completed") return "success";
  if (status === "in_progress") return "accent";
  if (status === "returned") return "danger";
  return "default";
}

function isDialogueGraphPayload(payload: Record<string, unknown>): payload is Record<string, unknown> & DialogueGraph {
  return Array.isArray(payload.nodes) && Array.isArray(payload.edges) && typeof payload.schema_version === "number";
}

export function ProjectManagementDetailView({
  workspaceId,
  project,
  locale,
  members,
  groups,
  isWorkspaceAdmin,
  onConfigureBatch,
  onBack,
  onOpenNewBatch,
  onProjectUpdated,
}: ProjectManagementDetailViewProps) {
  const isZh = locale === "zh-CN";
  const [activeTab, setActiveTab] = useState<ManagementTab>(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    if (t === "overview" || t === "details" || t === "metrics" || t === "export" || t === "members") {
      return t;
    }
    return "overview";
  });
  const [deepLinkApplied, setDeepLinkApplied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Full-page read-only task / data inspector (NOT a cramped sidebar!)
  const [inspectingTask, setInspectingTask] = useState<ProjectTaskDetailRow | null>(null);
  const [inspectingData, setInspectingData] = useState<ProjectDataDetailRow | null>(null);

  // Overview state & filters
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [overviewSearch, setOverviewSearch] = useState("");
  const [overviewStatusFilter, setOverviewStatusFilter] = useState("all");

  // Details state & filters
  const [detailsMode, setDetailsMode] = useState<DetailsMode>("tasks");
  const [details, setDetails] = useState<ProjectDetails | null>(null);
  const [detailsSearch, setDetailsSearch] = useState("");
  const [detailsBatchId, setDetailsBatchId] = useState("");
  const [detailsStepId, setDetailsStepId] = useState("");
  const [detailsStatus, setDetailsStatus] = useState("all");
  const [detailsUserId, setDetailsUserId] = useState("");

  // Metrics state & filters
  const [metrics, setMetrics] = useState<ProjectMetrics | null>(null);
  const [metricsSearch, setMetricsSearch] = useState("");
  const [metricsBatchId, setMetricsBatchId] = useState("");
  const [metricsStepId, setMetricsStepId] = useState("");
  const [metricsUserId, setMetricsUserId] = useState("");
  const taskView = activeTab === "details";
  const metricView = activeTab === "metrics";
  usePageLayer({
    view: "project", project_id: project.id, tab: activeTab,
    ...(taskView ? {
      mode: detailsMode,
      batch_id: inspectingTask?.batch_id ?? inspectingData?.batch_id ?? (detailsBatchId || undefined),
      step_id: inspectingTask?.step_id ?? (detailsStepId || undefined),
      user_id: detailsUserId || undefined, status: detailsStatus === "all" ? undefined : detailsStatus,
      query: detailsSearch.slice(0, 256),
      annotation_id: detailsMode === "tasks" ? inspectingTask?.attempt_id : undefined,
      source_id: detailsMode === "data" ? inspectingData?.source_item_id : undefined,
    } : metricView ? {
      query: metricsSearch.slice(0, 256), batch_id: metricsBatchId || undefined,
      step_id: metricsStepId || undefined, user_id: metricsUserId || undefined,
    } : {}),
  }, project.name);


  const [editing, setEditing] = useState<{
    batchId: string; stepId?: string; title: string; value: StepAssignment;
  } | null>(null);
  const [assignmentError, setAssignmentError] = useState("");

  // Batch Sample Import modal
  const [importBatch, setImportBatch] = useState<{ id: string; name: string } | null>(null);

  // Admin task scheduling actions (reassign attempt / cancel work item)
  const [reassignTarget, setReassignTarget] = useState<ProjectTaskDetailRow | null>(null);
  const [reassignUserId, setReassignUserId] = useState<string>("");
  const [cancelTarget, setCancelTarget] = useState<ProjectTaskDetailRow | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [actionBusy, setActionBusy] = useState(false);

  // Project Edit modal (Project metadata + Batch Step Batch-Claim settings)
  const [editProjectOpen, setEditProjectOpen] = useState(false);
  const [editProjName, setEditProjName] = useState(project.name);
  const [editProjDesc, setEditProjDesc] = useState(project.description);
  const [editStepConfigs, setEditStepConfigs] = useState<
    Array<{
      batchId: string;
      batchName: string;
      stepId: string;
      stepName: string;
      stepKind: string;
      claimMode: "single" | "batch_reserve";
      maxReserved: number;
      leaseSeconds: number;
      reservationSeconds: number;
    }>
  >([]);
  const [editSaving, setEditSaving] = useState(false);

  function openEditProjectModal() {
    setEditProjName(project.name);
    setEditProjDesc(project.description);
    const rows = (overview?.batches ?? []).flatMap(b =>
      b.steps.map(s => ({
        batchId: b.batch_id,
        batchName: b.batch_name,
        stepId: s.id,
        stepName: s.name,
        stepKind: s.kind,
        claimMode: (s.claim_mode ?? "single") as "single" | "batch_reserve",
        maxReserved: s.max_reserved_per_user ?? 5,
        leaseSeconds: s.lease_seconds ?? 900,
        reservationSeconds: s.reservation_seconds ?? 1800,
      })),
    );
    setEditStepConfigs(rows);
    setEditProjectOpen(true);
  }

  async function handleSaveProjectEdit() {
    if (!editProjName.trim()) return;
    setEditSaving(true);
    setError(null);
    const projRes = await updateProjectApi(workspaceId, project.id, {
      name: editProjName.trim(),
      description: editProjDesc.trim(),
    });
    if (!projRes.ok) {
      setEditSaving(false);
      setError(projRes.error?.message ?? "Failed to update project");
      return;
    }
    for (const st of editStepConfigs) {
      const clampedMax = Math.max(1, Math.min(100, Number(st.maxReserved) || 5));
      const stepRes = await updateBatchStepApi(workspaceId, st.batchId, st.stepId, {
        claim_mode: st.claimMode,
        max_reserved_per_user: clampedMax,
        lease_seconds: Math.max(30, Number(st.leaseSeconds) || 900),
        reservation_seconds: Math.max(30, Number(st.reservationSeconds) || 1800),
      });
      if (!stepRes.ok) {
        setEditSaving(false);
        setError(stepRes.error?.message ?? `Failed to update step ${st.stepName}`);
        return;
      }
    }
    setEditSaving(false);
    setEditProjectOpen(false);
    onProjectUpdated?.(projRes.data);
    setNotice(isZh ? "项目设置与批量领取策略已保存" : "Project settings & batch claim policy saved");
    await loadOverview();
  }

  const loadOverview = useCallback(async () => {
    const res = await fetchProjectOverviewApi(workspaceId, project.id);
    if (res.ok) setOverview(res.data);
    else setError(res.error?.message ?? "Failed to load project overview");
  }, [workspaceId, project.id]);

  const loadDetails = useCallback(async () => {
    const res = await fetchProjectDetailsApi(workspaceId, project.id, {
      search: detailsSearch.trim() || undefined,
      batchId: detailsBatchId || undefined,
      stepId: detailsStepId || undefined,
      status: detailsStatus,
      userId: detailsUserId || undefined,
    });
    if (res.ok) setDetails(res.data);
    else setError(res.error?.message ?? "Failed to load project details");
  }, [workspaceId, project.id, detailsSearch, detailsBatchId, detailsStepId, detailsStatus, detailsUserId]);

  const loadMetrics = useCallback(async () => {
    const res = await fetchProjectMetricsApi(workspaceId, project.id, {
      search: metricsSearch.trim() || undefined,
      batchId: metricsBatchId || undefined,
      stepId: metricsStepId || undefined,
      userId: metricsUserId || undefined,
    });
    if (res.ok) setMetrics(res.data);
    else setError(res.error?.message ?? "Failed to load project metrics");
  }, [workspaceId, project.id, metricsSearch, metricsBatchId, metricsStepId, metricsUserId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (activeTab === "details") void loadDetails();
  }, [activeTab, loadDetails]);

  useEffect(() => {
    if (activeTab === "metrics") void loadMetrics();
  }, [activeTab, loadMetrics]);

  async function handleConfirmReassign() {
    if (!reassignTarget) return;
    setActionBusy(true);
    setError(null);
    const res = await assignAttemptApi(
      workspaceId,
      reassignTarget.attempt_id,
      reassignUserId || null,
    );
    setActionBusy(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to reassign task");
      return;
    }
    const targetName = members.find(m => m.user_id === reassignUserId)?.username;
    setNotice(
      reassignUserId
        ? isZh
          ? `已将样本 ${reassignTarget.stable_sample_key} 改派给 ${targetName ?? reassignUserId.slice(0, 8)}。`
          : `Reassigned ${reassignTarget.stable_sample_key} to ${targetName ?? reassignUserId.slice(0, 8)}.`
        : isZh
          ? `已清除样本 ${reassignTarget.stable_sample_key} 的指定执行人。`
          : `Cleared designated assignee for ${reassignTarget.stable_sample_key}.`,
    );
    setReassignTarget(null);
    await Promise.all([loadDetails(), loadOverview()]);
  }

  async function handleConfirmCancelWorkItem() {
    if (!cancelTarget || !cancelReason.trim()) return;
    setActionBusy(true);
    setError(null);
    const res = await cancelWorkItemApi(workspaceId, cancelTarget.work_item_id, cancelReason.trim());
    setActionBusy(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to cancel work item");
      return;
    }
    setNotice(
      isZh
        ? `已取消工作项 ${cancelTarget.stable_sample_key}（状态：${res.data.lifecycle}）。`
        : `Cancelled work item ${cancelTarget.stable_sample_key} (lifecycle: ${res.data.lifecycle}).`,
    );
    setCancelTarget(null);
    setCancelReason("");
    await Promise.all([loadDetails(), loadOverview()]);
  }

  const allBatches = overview?.batches ?? [];
  const reassignStep = allBatches.flatMap(b => b.steps).find(s => s.id === reassignTarget?.step_id);
  const reassignMembers = reassignStep ? eligibleMembers(reassignStep, members, groups) : [];

  async function saveAssignment() {
    if (!editing || actionBusy) return;
    setActionBusy(true);
    const result = editing.stepId
      ? await updateBatchStepApi(workspaceId, editing.batchId, editing.stepId, { assignment: editing.value })
      : await setBatchReviewersApi(workspaceId, editing.batchId, editing.value);
    setActionBusy(false);
    if (!result.ok) {
      setAssignmentError(result.error?.message ?? "Could not update assignment");
      return;
    }
    setEditing(null);
    setNotice(isZh ? "已更新参与人员" : "Participants updated");
    await loadOverview();
  }

  const allSteps = useMemo(() => {
    const seen = new Map<string, { id: string; label: string; batchId: string }>();
    for (const b of allBatches) {
      for (const s of b.steps) {
        seen.set(s.id, { id: s.id, label: `${b.batch_name} · ${s.name} (${s.kind})`, batchId: b.batch_id });
      }
    }
    return Array.from(seen.values());
  }, [allBatches]);

  const filteredOverviewBatches = useMemo(() => {
    return allBatches.filter(b => {
      if (overviewSearch.trim() && !b.batch_name.toLowerCase().includes(overviewSearch.trim().toLowerCase())) {
        return false;
      }
      if (overviewStatusFilter === "completed") return b.total_items > 0 && b.completion_rate >= 100;
      if (overviewStatusFilter === "in_progress") return b.completion_rate < 100;
      return true;
    });
  }, [allBatches, overviewSearch, overviewStatusFilter]);

  useEffect(() => {
    if (deepLinkApplied || !details) return;
    const params = new URLSearchParams(window.location.search);
    const attemptId = params.get("attemptId");
    const sampleKey = params.get("sampleKey");
    if (attemptId) {
      const found = details.tasks.find(t => t.attempt_id === attemptId);
      if (found) setInspectingTask(found);
      setDeepLinkApplied(true);
    } else if (sampleKey) {
      const foundData = details.items.find(i => i.stable_sample_key === sampleKey);
      if (foundData) {
        setDetailsMode("data");
        setInspectingData(foundData);
      } else {
        const foundTask = details.tasks.find(t => t.stable_sample_key === sampleKey);
        if (foundTask) setInspectingTask(foundTask);
      }
      setDeepLinkApplied(true);
    }
  }, [details, deepLinkApplied]);

  // === Full-Page Read-Only Task / Data Inspector (triggered by 👁️ Eye button!) ===
  if (inspectingTask || inspectingData) {
    const sampleKey = inspectingTask?.stable_sample_key ?? inspectingData?.stable_sample_key ?? "";
    const batchName = inspectingTask?.batch_name ?? inspectingData?.batch_name ?? "";
    const statusVal = inspectingTask?.status ?? inspectingData?.current_status ?? "";
    const inputPayload = inspectingTask?.input_payload ?? inspectingData?.input_payload ?? {};
    const annotationPayload = inspectingTask?.annotation_payload ?? inspectingData?.latest_payload ?? {};
    const isGraph = isDialogueGraphPayload(annotationPayload);
    const inspectNewTabHref = inspectingTask
      ? `/projects?projectId=${encodeURIComponent(project.id)}&tab=details&attemptId=${encodeURIComponent(inspectingTask.attempt_id)}`
      : `/projects?projectId=${encodeURIComponent(project.id)}&tab=details&sampleKey=${encodeURIComponent(sampleKey)}`;

    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-cedar-surface px-5 py-3.5">
          <div className="flex items-center gap-3">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                setInspectingTask(null);
                setInspectingData(null);
              }}
            >
              <ArrowLeft className="h-4 w-4" />
              {isZh ? "返回任务与数据" : "Back to Tasks & Data"}
            </Button>
            <div>
              <div className="flex items-center gap-2">
                <Eye className="h-4 w-4 text-cedar-primary" />
                <h2 className="font-mono text-sm font-bold text-cedar-ink">{sampleKey}</h2>
                <Chip size="sm" variant="soft" color="accent">
                  {isZh ? "管理员只读视图" : "Admin Read-Only"}
                </Chip>
                <Chip size="sm" variant="soft" color={statusChipColor(statusVal)}>
                  {statusVal}
                </Chip>
              </div>
              <p className="text-xs text-cedar-muted">
                {project.name} · {batchName}
                {inspectingTask ? ` · ${inspectingTask.step_name} (Round ${inspectingTask.round}) · ${inspectingTask.assignee_username ?? "Unassigned"}` : ""}
              </p>
            </div>
          </div>
          <a
            href={inspectNewTabHref}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-cedar-border bg-cedar-bg px-3 py-1.5 text-xs font-semibold text-cedar-ink transition-colors hover:border-cedar-primary hover:text-cedar-primary"
          >
            <ExternalLink className="h-3.5 w-3.5" />
            {isZh ? "在新标签页打开" : "Open in New Tab"}
          </a>
        </div>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-5 rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "原始输入材料 (Input Payload)" : "Input Payload"}
            </div>
            <StructuredFields data={inputPayload} />
          </div>

          <div className="lg:col-span-7 rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "标注内容 (Read-Only)" : "Annotation Payload (Read-Only)"}
            </div>
            {isGraph ? (
              <DialogueGraphEditor
                graph={annotationPayload}
                onChange={() => {}}
                locale={locale}
                readOnly
              />
            ) : Object.keys(annotationPayload).length === 0 ? (
              <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg py-10 text-center text-xs text-cedar-subtle">
                {isZh ? "该任务尚未提交标注内容" : "No annotation payload submitted yet"}
              </div>
            ) : (
              <StructuredFields data={annotationPayload} />
            )}
          </div>
        </div>

        {inspectingData && inspectingData.trail.length > 0 && (
          <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "完整工作流流转记录 (Workflow Trail)" : "Full Workflow Trail"}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {inspectingData.trail.map((step, i) => (
                <div key={step.attempt_id} className="flex items-center gap-2">
                  <div className="rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2.5 text-xs space-y-1">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-cedar-ink">
                        R{step.round} · {step.step_name}
                      </span>
                      <Chip size="sm" variant="soft" color={statusChipColor(step.status)}>
                        {step.status}
                      </Chip>
                    </div>
                    <div className="text-[11px] text-cedar-muted">
                      {step.assignee_username ?? (isZh ? "未领取" : "Unassigned")}
                    </div>
                    {step.return_reason && (
                      <div className="text-[11px] text-red-600">{step.return_reason}</div>
                    )}
                  </div>
                  {i < inspectingData.trail.length - 1 && <ArrowRight className="h-4 w-4 text-cedar-subtle" />}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  // === Main Full-Page Project Management View ===
  return (
    <div className="space-y-5">
      {/* Top Bar: Back + Project Title + Quick Action */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" onPress={onBack}>
            <ArrowLeft className="h-4 w-4" />
            {isZh ? "返回项目列表" : "All Projects"}
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <FolderKanban className="h-4 w-4 text-cedar-primary" />
              <h1 className="text-lg font-bold tracking-tight text-cedar-ink">{project.name}</h1>
              <RecordId value={project.id} displayId={project.display_id} locale={locale} />
            </div>
            {project.description && <p className="text-xs text-cedar-muted">{project.description}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" onPress={openEditProjectModal}>
            <Pencil className="h-3.5 w-3.5" />
            {isZh ? "编辑项目" : "Edit Project"}
          </Button>
          <Button size="sm" variant="primary" onPress={onOpenNewBatch}>
            <Plus className="h-4 w-4" />
            {isZh ? "新建批次 (Batch)" : "New Batch"}
          </Button>
        </div>
      </div>

      {/* Page-Level Navigation Switch Bar: Overview | Details | Metrics | Export | Step assignments */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-cedar-border bg-cedar-surface p-1.5">
        {(
          [
            ["overview", isZh ? "总览 (Overview)" : "Overview", <Layers className="h-4 w-4" />],
            ["details", isZh ? "任务与数据 (Tasks & Data)" : "Tasks & Data", <ListChecks className="h-4 w-4" />],
            ["metrics", isZh ? "效率指标 (Metrics)" : "Metrics", <BarChart3 className="h-4 w-4" />],
            ["export", isZh ? "导出与回归 (Export)" : "Export", <Download className="h-4 w-4" />],
            ["members", isZh ? "步骤分配" : "Step assignments", <Users className="h-4 w-4" />],
          ] as [ManagementTab, string, React.ReactNode][]
        ).map(([key, label, icon]) => {
          const active = activeTab === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() => {
                setActiveTab(key);
                setError(null);
                setNotice(null);
              }}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
                active
                  ? "bg-cedar-primary text-white shadow-xs"
                  : "text-cedar-muted hover:bg-cedar-surface-muted hover:text-cedar-ink"
              }`}
            >
              {icon}
              <span>{label}</span>
            </button>
          );
        })}
      </div>

      {error && <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">{error}</div>}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      {/* TAB 1: OVERVIEW (Overall progress grouped by Batch) */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          {/* KPI Strip — Row 1: Progress Metrics */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "总批次数" : "Batches"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-ink">{overview?.total_batches ?? 0}</div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "总样本数" : "Total Items"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-ink">{overview?.total_items ?? 0}</div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "已通过 (Accepted)" : "Accepted"}</div>
              <div className="mt-1 text-lg font-bold text-emerald-600">{overview?.accepted_items ?? 0}</div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "标注中 / 退回" : "In Progress / Returned"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-primary">
                {overview?.in_progress_items ?? 0} / <span className="text-red-500">{overview?.returned_attempts ?? 0}</span>
              </div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "整体完成率" : "Completion"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-ink">{overview?.overall_completion_rate ?? 0}%</div>
            </div>
          </div>

          {/* KPI Strip — Row 2: Project Template & Uploaded Source Data */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {overview?.template_id && overview?.template_name ? (
              <a
                href={`/templates?templateId=${encodeURIComponent(overview.template_id)}`}
                target="_blank"
                rel="noopener noreferrer"
                className="group flex items-center justify-between gap-3 rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3 transition-colors hover:border-cedar-primary hover:bg-cedar-primary-soft/30"
                title={(overview?.template_sources ?? []).join(", ") || undefined}
              >
                <div className="min-w-0">
                  <div className="text-[11px] text-cedar-subtle">{isZh ? "来源模板" : "Source Template"}</div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm font-bold text-cedar-ink group-hover:text-cedar-primary-hover">
                    <FileCode2 className="h-4 w-4 shrink-0 text-cedar-primary" />
                    <span className="truncate">{overview.template_name}</span>
                    <Chip size="sm" variant="soft">v{overview.template_version ?? 1}</Chip>
                    {(overview?.template_sources?.length ?? 0) > 1 && (
                      <span className="text-xs font-normal text-cedar-muted">
                        {isZh
                          ? `（共 ${overview?.template_sources?.length} 个模板版本）`
                          : `(${overview?.template_sources?.length} template versions)`}
                      </span>
                    )}
                  </div>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-cedar-surface-muted px-2.5 py-1.5 text-xs font-semibold text-cedar-muted transition-colors group-hover:bg-cedar-primary-soft group-hover:text-cedar-primary-hover">
                  <ExternalLink className="h-3.5 w-3.5" />
                  {isZh ? "查看模板" : "Open"}
                </span>
              </a>
            ) : (
              <div
                className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3"
                title={(overview?.template_sources ?? []).join(", ") || undefined}
              >
                <div className="text-[11px] text-cedar-subtle">{isZh ? "来源模板" : "Source Template"}</div>
                <div className="mt-1.5 text-sm font-semibold text-cedar-subtle">—</div>
              </div>
            )}
            {overview?.source_download_url ? (
              <a
                href={overview.source_download_url}
                download
                className="group flex items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-cedar-surface px-4 py-3 transition-colors hover:border-cedar-primary hover:bg-cedar-primary-soft/40"
                title={isZh ? "点击下载项目上传的原始样本与附件 (.zip)" : "Click to download uploaded project source samples & attachments (.zip)"}
              >
                <div>
                  <div className="text-[11px] text-cedar-subtle">{isZh ? "上传数据源" : "Source Data"}</div>
                  <div className="mt-1.5 flex items-center gap-2 text-sm font-bold text-cedar-primary-hover">
                    <span>{isZh ? `${overview.total_items} 条原始样本` : `${overview.total_items} source items`}</span>
                    {(overview.source_media_count ?? 0) > 0 && (
                      <span className="text-xs font-medium text-cedar-muted">
                        · {overview.source_media_count} {isZh ? "个媒体附件" : "media files"}
                      </span>
                    )}
                  </div>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-cedar-primary-soft px-3 py-1.5 text-xs font-semibold text-cedar-primary-hover transition-colors group-hover:bg-cedar-primary group-hover:text-white">
                  <Download className="h-3.5 w-3.5" />
                  {isZh ? "下载 .zip" : "Download .zip"}
                </span>
              </a>
            ) : (
              <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
                <div className="text-[11px] text-cedar-subtle">{isZh ? "上传数据源" : "Source Data"}</div>
                <div className="mt-1.5 text-sm font-semibold text-cedar-subtle">
                  {isZh ? "暂无上传样本" : "No uploaded samples yet"}
                </div>
              </div>
            )}
          </div>

          {/* Overview Search & Filter Bar */}
          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-cedar-border bg-cedar-surface p-4">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
              <Input
                value={overviewSearch}
                onChange={e => setOverviewSearch(e.target.value)}
                placeholder={isZh ? "按 Batch 名称搜索..." : "Search batches by keyword..."}
                className="w-full pl-8"
              />
            </div>
            <CedarSelect
              size="sm"
              className="min-w-[150px]"
              value={overviewStatusFilter}
              onChange={setOverviewStatusFilter}
              options={[
                { value: "all", label: isZh ? "全部进度状态" : "All Progress" },
                { value: "in_progress", label: isZh ? "进行中" : "In Progress" },
                { value: "completed", label: isZh ? "已完成 (100%)" : "Completed (100%)" },
              ]}
            />
          </div>

          {/* Batch Progress Cards */}
          <div className="space-y-3">
            {filteredOverviewBatches.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface py-12 text-center text-xs text-cedar-muted">
                {isZh ? "暂无匹配的批次，点击右上角新建批次。" : "No matching batches found."}
              </div>
            ) : (
              filteredOverviewBatches.map(b => (
                <div key={b.batch_id} className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-bold text-cedar-ink">{b.batch_name}</span>
                        <RecordId value={b.batch_id} displayId={b.display_id} locale={locale} />
                        <Chip size="sm" variant="soft" color={b.completion_rate >= 100 ? "success" : "accent"}>
                          {b.completion_rate}%
                        </Chip>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-cedar-muted">
                        {b.steps.map((s, idx) => (
                          <span key={s.id} className="inline-flex items-center gap-1">
                            <span className="rounded bg-cedar-surface-muted px-1.5 py-0.5 font-medium text-cedar-ink">
                              {s.name} ({s.kind})
                            </span>
                            <RecordId value={s.id} displayId={s.display_id} locale={locale} />
                            {idx < b.steps.length - 1 && <span>→</span>}
                          </span>
                        ))}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="primary"
                        onPress={() => setImportBatch({ id: b.batch_id, name: b.batch_name })}
                      >
                        <Upload className="h-3.5 w-3.5" />
                        {isZh ? "导入样本" : "Import Samples"}
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onPress={() => {
                          setDetailsBatchId(b.batch_id);
                          setActiveTab("details");
                        }}
                      >
                        {isZh ? "查看批次明细" : "Inspect Details"}
                      </Button>
                    </div>
                  </div>

                  {/* Progress bar */}
                  <div className="h-2 w-full overflow-hidden rounded-full bg-cedar-surface-muted">
                    <div
                      className="h-full rounded-full bg-cedar-primary transition-all"
                      style={{ width: `${Math.min(100, b.completion_rate)}%` }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-4 text-xs text-cedar-muted">
                    <span>{isZh ? "总样本" : "Total"}: <strong className="text-cedar-ink">{b.total_items}</strong></span>
                    <span>{isZh ? "待领取" : "Ready"}: <strong className="text-cedar-ink">{b.ready_count}</strong></span>
                    <span>{isZh ? "进行中" : "Claimed"}: <strong className="text-cedar-primary">{b.in_progress_count}</strong></span>
                    <span>{isZh ? "已提交" : "Submitted"}: <strong className="text-cedar-ink">{b.submitted_count}</strong></span>
                    <span>{isZh ? "已通过" : "Accepted"}: <strong className="text-emerald-600">{b.accepted_count}</strong></span>
                    <span>{isZh ? "退回" : "Returned"}: <strong className="text-red-500">{b.returned_count}</strong></span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TAB 2: DETAILS (Switch between By Tasks + 👁️ Eye Read-Only & By Data Workflow Trail) */}
      {activeTab === "details" && (
        <div className="space-y-4">
          {/* Sub-mode Switcher + Search + Specific Filters (Batch / Step / User / Status) */}
          <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="inline-flex rounded-xl border border-cedar-border bg-cedar-bg p-1">
                <button
                  type="button"
                  onClick={() => setDetailsMode("tasks")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    detailsMode === "tasks" ? "bg-cedar-surface text-cedar-ink shadow-xs" : "text-cedar-muted"
                  }`}
                >
                  {isZh ? `按任务查看 (${details?.tasks.length ?? 0})` : `By Tasks (${details?.tasks.length ?? 0})`}
                </button>
                <button
                  type="button"
                  onClick={() => setDetailsMode("data")}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                    detailsMode === "data" ? "bg-cedar-surface text-cedar-ink shadow-xs" : "text-cedar-muted"
                  }`}
                >
                  {isZh ? `按数据工作流查看 (${details?.items.length ?? 0})` : `By Data Trail (${details?.items.length ?? 0})`}
                </button>
              </div>
              <Button size="sm" variant="ghost" onPress={() => {
                setDetailsSearch("");
                setDetailsBatchId("");
                setDetailsStepId("");
                setDetailsStatus("all");
                setDetailsUserId("");
              }}>
                {isZh ? "重置筛选" : "Reset Filters"}
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
                <Input
                  value={detailsSearch}
                  onChange={e => setDetailsSearch(e.target.value)}
                  placeholder={isZh ? "搜索样本 Key / 人员 / 批次..." : "Search key, user, batch..."}
                  className="w-full pl-8"
                />
              </div>
              <CedarSelect
                size="sm"
                className="w-full"
                value={detailsBatchId}
                onChange={v => {
                  setDetailsBatchId(v);
                  setDetailsStepId("");
                }}
                placeholder={isZh ? "按 Batch 筛选" : "All Batches"}
                options={allBatches.map(b => ({ value: b.batch_id, label: b.batch_name }))}
              />
              <CedarSelect
                size="sm"
                className="w-full"
                value={detailsStepId}
                onChange={setDetailsStepId}
                placeholder={isZh ? "按 Step 筛选" : "All Steps"}
                options={allSteps
                  .filter(s => !detailsBatchId || s.batchId === detailsBatchId)
                  .map(s => ({ value: s.id, label: s.label }))}
              />
              <CedarSelect
                size="sm"
                className="w-full"
                value={detailsUserId}
                onChange={setDetailsUserId}
                placeholder={isZh ? "按人员筛选" : "All Assignees"}
                options={members.map(m => ({ value: m.user_id, label: m.username }))}
              />
              <CedarSelect
                size="sm"
                className="w-full"
                value={detailsStatus}
                onChange={setDetailsStatus}
                options={[
                  { value: "all", label: isZh ? "全部状态" : "All Statuses" },
                  { value: "ready", label: "Ready" },
                  { value: "in_progress", label: "In Progress" },
                  { value: "completed", label: "Completed" },
                  { value: "accepted", label: "Accepted" },
                  { value: "returned", label: "Returned" },
                ]}
              />
            </div>
          </div>

          {detailsMode === "tasks" ? (
            <div className="overflow-x-auto rounded-2xl border border-cedar-border bg-cedar-surface">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                    <th className="w-px whitespace-nowrap px-4 py-3">{isZh ? "任务尝试 ID" : "Attempt ID"}</th>
                    <th className="px-4 py-3 font-semibold">{isZh ? "样本 Key" : "Sample Key"}</th>
                    <th className="px-4 py-3 font-semibold">Batch / Step</th>
                    <th className="px-4 py-3 font-semibold">{isZh ? "轮次" : "Round"}</th>
                    <th className="px-4 py-3 font-semibold">{isZh ? "状态" : "Status"}</th>
                    <th className="px-4 py-3 font-semibold">{isZh ? "执行人" : "Assignee"}</th>
                    <th className="px-4 py-3 font-semibold text-right">{isZh ? "操作" : "Actions"}</th>
                  </tr>
                </thead>
                <tbody>
                  {(details?.tasks ?? []).length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-10 text-center text-cedar-subtle">
                        {isZh ? "没有匹配的任务记录" : "No matching task attempts"}
                      </td>
                    </tr>
                  ) : (
                    (details?.tasks ?? []).map(row => {
                      const canManage = row.status === "ready" || row.status === "in_progress";
                      return (
                        <tr key={row.attempt_id} className="border-b border-cedar-separator last:border-b-0 hover:bg-cedar-surface-subtle">
                          <td className="w-px whitespace-nowrap px-4 py-3"><RecordId value={row.attempt_id} displayId={row.display_id} locale={locale} /></td>
                          <td className="px-4 py-3 font-mono font-semibold text-cedar-ink">{row.stable_sample_key}</td>
                          <td className="px-4 py-3">
                            <div className="font-medium text-cedar-ink">{row.batch_name}</div>
                            <div className="text-[11px] text-cedar-muted">{row.step_name} ({row.step_kind})</div>
                          </td>
                          <td className="px-4 py-3 font-mono">R{row.round}</td>
                          <td className="px-4 py-3">
                            <Chip size="sm" variant="soft" color={statusChipColor(row.status)}>
                              {row.status}
                            </Chip>
                          </td>
                          <td className="px-4 py-3 text-cedar-muted">{row.assignee_username ?? "—"}</td>
                          <td className="px-4 py-3 text-right">
                            <div className="flex items-center justify-end gap-1.5">
                              {canManage && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onPress={() => {
                                      setReassignTarget(row);
                                      setReassignUserId(row.assignee_user_id ?? "");
                                    }}
                                  >
                                    <UserCheck className="h-3.5 w-3.5" />
                                    {isZh ? "改派" : "Assign"}
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="danger-soft"
                                    onPress={() => {
                                      setCancelTarget(row);
                                      setCancelReason("");
                                    }}
                                  >
                                    <Ban className="h-3.5 w-3.5" />
                                    {isZh ? "取消" : "Cancel"}
                                  </Button>
                                </>
                              )}
                              <Button
                                isIconOnly
                                size="sm"
                                variant="secondary"
                                aria-label="Read-only inspect task"
                                onPress={() => setInspectingTask(row)}
                              >
                                <Eye className="h-4 w-4 text-cedar-primary" />
                              </Button>
                              <a
                                href={`/projects?projectId=${encodeURIComponent(project.id)}&tab=details&attemptId=${encodeURIComponent(row.attempt_id)}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={isZh ? "在新标签页打开只读视图" : "Open read-only view in new tab"}
                                title={isZh ? "在新标签页打开" : "Open in new tab"}
                                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-cedar-border bg-cedar-surface text-cedar-muted transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="space-y-3">
              {(details?.items ?? []).length === 0 ? (
                <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface py-10 text-center text-xs text-cedar-subtle">
                  {isZh ? "没有匹配的样本数据" : "No matching data items"}
                </div>
              ) : (
                (details?.items ?? []).map(item => (
                  <div key={item.source_item_id} className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-cedar-ink">{item.stable_sample_key}</span>
                        <RecordId value={item.source_item_id} displayId={item.display_id} locale={locale} />
                        <Chip size="sm" variant="soft">{item.batch_name}</Chip>
                        <Chip size="sm" variant="soft" color={statusChipColor(item.current_status)}>
                          {item.current_status}
                        </Chip>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Button size="sm" variant="secondary" onPress={() => setInspectingData(item)}>
                          <Eye className="h-3.5 w-3.5" />
                          {isZh ? "查看数据详情" : "View Data"}
                        </Button>
                        <a
                          href={`/projects?projectId=${encodeURIComponent(project.id)}&tab=details&sampleKey=${encodeURIComponent(item.stable_sample_key)}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={isZh ? "在新标签页打开" : "Open in new tab"}
                          className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-cedar-border bg-cedar-surface text-cedar-muted transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {item.trail.length === 0 ? (
                        <span className="text-xs text-cedar-subtle">{isZh ? "尚未进入工作流" : "Not started"}</span>
                      ) : (
                        item.trail.map((t, idx) => (
                          <div key={t.attempt_id} className="flex items-center gap-1.5 text-xs">
                            <span className="inline-flex items-center gap-1.5 rounded-lg border border-cedar-separator bg-cedar-bg px-2.5 py-1">
                              <span className="font-semibold text-cedar-ink">R{t.round} {t.step_name}</span>
                              <span className="text-cedar-muted">({t.assignee_username ?? "—"})</span>
                              <Chip size="sm" variant="soft" color={statusChipColor(t.status)}>
                                {t.status}
                              </Chip>
                            </span>
                            {idx < item.trail.length - 1 && <ArrowRight className="h-3.5 w-3.5 text-cedar-subtle" />}
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: METRICS (User productivity & work duration per Batch / Step) */}
      {activeTab === "metrics" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "累计工作时长" : "Total Active Duration"}</div>
              <div className="mt-1 flex items-center gap-1.5 text-lg font-bold text-cedar-ink">
                <Clock className="h-4 w-4 text-cedar-primary" />
                {formatWorkSeconds(metrics?.total_active_seconds ?? 0)}
              </div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "总提交次数" : "Total Submissions"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-ink">{metrics?.total_submitted ?? 0}</div>
            </div>
            <div className="rounded-xl border border-cedar-border bg-cedar-surface px-4 py-3">
              <div className="text-[11px] text-cedar-subtle">{isZh ? "统计维度行数" : "User × Step Rows"}</div>
              <div className="mt-1 text-lg font-bold text-cedar-ink">{metrics?.rows.length ?? 0}</div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4 rounded-2xl border border-cedar-border bg-cedar-surface p-4">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
              <Input
                value={metricsSearch}
                onChange={e => setMetricsSearch(e.target.value)}
                placeholder={isZh ? "搜索人员 / 批次 / 环节..." : "Search member, batch, step..."}
                className="w-full pl-8"
              />
            </div>
            <CedarSelect
              size="sm"
              className="w-full"
              value={metricsUserId}
              onChange={setMetricsUserId}
              placeholder={isZh ? "按人员筛选" : "All Members"}
              options={members.map(m => ({ value: m.user_id, label: m.username }))}
            />
            <CedarSelect
              size="sm"
              className="w-full"
              value={metricsBatchId}
              onChange={v => {
                setMetricsBatchId(v);
                setMetricsStepId("");
              }}
              placeholder={isZh ? "按 Batch 筛选" : "All Batches"}
              options={allBatches.map(b => ({ value: b.batch_id, label: b.batch_name }))}
            />
            <CedarSelect
              size="sm"
              className="w-full"
              value={metricsStepId}
              onChange={setMetricsStepId}
              placeholder={isZh ? "按 Step 筛选" : "All Steps"}
              options={allSteps
                .filter(s => !metricsBatchId || s.batchId === metricsBatchId)
                .map(s => ({ value: s.id, label: s.label }))}
            />
          </div>

          <div className="overflow-x-auto rounded-2xl border border-cedar-border bg-cedar-surface">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                  <th className="px-4 py-3 font-semibold">{isZh ? "人员" : "Member"}</th>
                  <th className="px-4 py-3 font-semibold">Batch</th>
                  <th className="px-4 py-3 font-semibold">{isZh ? "环节 (Step)" : "Step"}</th>
                  <th className="px-4 py-3 font-semibold text-center">{isZh ? "领取" : "Claimed"}</th>
                  <th className="px-4 py-3 font-semibold text-center">{isZh ? "提交" : "Submitted"}</th>
                  <th className="px-4 py-3 font-semibold text-center">{isZh ? "通过" : "Accepted"}</th>
                  <th className="px-4 py-3 font-semibold text-center">{isZh ? "退回" : "Returned"}</th>
                  <th className="px-4 py-3 font-semibold text-right">{isZh ? "工作时长" : "Active Time"}</th>
                  <th className="px-4 py-3 font-semibold text-right">{isZh ? "单条均耗" : "Avg / Submit"}</th>
                </tr>
              </thead>
              <tbody>
                {(metrics?.rows ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={9} className="px-4 py-10 text-center text-cedar-subtle">
                      {isZh ? "暂无工作量指标记录" : "No productivity metrics recorded yet"}
                    </td>
                  </tr>
                ) : (
                  (metrics?.rows ?? []).map(r => (
                    <tr key={`${r.user_id}-${r.batch_id}-${r.step_id}`} className="border-b border-cedar-separator last:border-b-0">
                      <td className="px-4 py-3 font-semibold text-cedar-ink">{r.username}</td>
                      <td className="px-4 py-3 text-cedar-muted">{r.batch_name}</td>
                      <td className="px-4 py-3">
                        <Chip size="sm" variant="soft">{r.step_name} ({r.step_kind})</Chip>
                      </td>
                      <td className="px-4 py-3 text-center tabular-nums">{r.claimed_count}</td>
                      <td className="px-4 py-3 text-center tabular-nums font-medium">{r.submitted_count}</td>
                      <td className="px-4 py-3 text-center tabular-nums text-emerald-600 font-semibold">{r.accepted_count}</td>
                      <td className="px-4 py-3 text-center tabular-nums text-red-500">{r.returned_count}</td>
                      <td className="px-4 py-3 text-right font-mono text-cedar-ink">{formatWorkSeconds(r.active_seconds)}</td>
                      <td className="px-4 py-3 text-right font-mono text-cedar-muted">{r.avg_seconds_per_submit}s</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: ASYNC EXPORT & MIGRATE TO DATASET */}
      {activeTab === "export" && (
        <ProjectExportPanel
          workspaceId={workspaceId}
          projectId={project.id}
          batches={allBatches}
          locale={locale}
        />
      )}

      {activeTab === "members" && (
        <div className="space-y-4">
          <p className="text-xs text-cedar-muted">
            {isZh ? "按批次分配成员和人员组。人员组成员变化会同步影响领取资格。" :
              "Assign people and groups per step. Changes in group membership apply immediately."}
          </p>
          {!allBatches.length && <p>{isZh ? "请先新建批次。" : "Create a batch to get started."}</p>}
          {allBatches.map(batch => {
            const rows: { id?: string; title: string; value: StepAssignment }[] = batch.steps.map(s => ({
              id: s.id, title: `${s.step_order}. ${s.name} · ${s.kind}`,
              value: { assigned_user_ids: s.assigned_user_ids, assigned_group_ids: s.assigned_group_ids },
            }));
            if (rows.length && batch.steps.every(s => s.kind === "annotate")) rows.push({
              title: isZh ? "数据集修改后的重新验收（工作区管理员指定）" : "Dataset re-acceptance (workspace admin only)",
              value: { assigned_user_ids: batch.reviewer_user_ids, assigned_group_ids: batch.reviewer_group_ids },
            });
            return (
              <section key={batch.batch_id} className="rounded-2xl border border-cedar-border bg-cedar-surface p-4">
                <h3 className="mb-3 text-sm font-semibold">{batch.batch_name}</h3>
                {!rows.length && <Button size="sm" onPress={() => onConfigureBatch(batch.batch_id)}>
                  {isZh ? "配置工作流" : "Configure workflow"}
                </Button>}
                {rows.map(({ id, title, value }) => {
                  const count = eligibleMembers(value, members, groups).length;
                  const names = [
                    ...value.assigned_group_ids.map(gid => "@" + (groups.find(g => g.id === gid)?.name ?? gid)),
                    ...value.assigned_user_ids.map(uid => members.find(m => m.user_id === uid)?.username ?? uid.slice(0, 8)),
                  ];
                  return (
                    <div key={id ?? "fallback"} className="flex items-center gap-3 border-t border-cedar-separator py-3 text-xs">
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold">{title}</div>
                        <div className="mt-1 break-words text-cedar-muted">{names.join(", ") || (isZh ? "未分配" : "Unassigned")}</div>
                      </div>
                      <span className={count ? "text-cedar-primary" : "text-amber-700"}>{count} {isZh ? "人" : "eligible"}</span>
                      {(id || isWorkspaceAdmin) && <Button size="sm" variant="secondary" onPress={() => {
                        setAssignmentError("");
                        setEditing({ batchId: batch.batch_id, stepId: id, title: batch.batch_name + " · " + title, value });
                      }}>{isZh ? "分配" : "Assign"}</Button>}
                    </div>
                  );
                })}
              </section>
            );
          })}
        </div>
      )}
      {editing && (
        <ModalDialog open title={editing.title} onClose={() => setEditing(null)}
          footer={<Button size="sm" variant="primary"
            isDisabled={actionBusy || !eligibleMembers(editing.value, members, groups).length}
            onPress={() => void saveAssignment()}>{isZh ? "保存分配" : "Save assignment"}</Button>}>
          <StepParticipants title={isZh ? "参与人员" : "Participants"} isZh={isZh} members={members}
            groups={groups} value={editing.value} onChange={value => setEditing({ ...editing, value })} />
          {editing.stepId && <p className="mt-3 text-xs text-cedar-muted">
            {isZh ? "失去资格的成员将释放已领取和已预留的任务，草稿保留。" :
              "People who lose access release their claims and reservations. Drafts are preserved."}
          </p>}
          {assignmentError && <p role="alert" className="text-xs text-red-600">{assignmentError}</p>}
        </ModalDialog>
      )}
      {importBatch && (
        <BatchImportModal
          open={Boolean(importBatch)}
          workspaceId={workspaceId}
          batchId={importBatch.id}
          batchName={importBatch.name}
          locale={locale}
          onClose={() => setImportBatch(null)}
          onImported={summary => {
            setNotice(summary);
            void loadOverview();
            if (activeTab === "details") void loadDetails();
          }}
        />
      )}

      {/* Project Edit Modal (Metadata + Batch Step Batch Claim Policy) */}
      <ModalDialog
        open={editProjectOpen}
        title={isZh ? "编辑项目与领取策略" : "Edit Project & Claim Policy"}
        subtitle={
          isZh
            ? "动态修改项目名称、描述以及各批次步骤的批量领取（Batch Claim）上限与模式。"
            : "Update project metadata and dynamically configure Batch Claim mode & per-user limit for each batch step."
        }
        maxWidthClass="max-w-3xl"
        onClose={() => setEditProjectOpen(false)}
        footer={
          <>
            <Button size="sm" variant="ghost" onPress={() => setEditProjectOpen(false)} isDisabled={editSaving}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              isDisabled={editSaving || !editProjName.trim()}
              onPress={() => void handleSaveProjectEdit()}
            >
              {editSaving ? (isZh ? "保存中..." : "Saving...") : isZh ? "保存修改" : "Save Changes"}
            </Button>
          </>
        }
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "项目名称" : "Project Name"}</label>
              <Input
                value={editProjName}
                onChange={e => setEditProjName(e.target.value)}
                className="w-full"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "项目描述" : "Description"}</label>
              <Input
                value={editProjDesc}
                onChange={e => setEditProjDesc(e.target.value)}
                className="w-full"
              />
            </div>
          </div>

          {editStepConfigs.length > 0 && (
            <div className="space-y-2.5">
              <div className="text-xs font-semibold text-cedar-ink">
                {isZh ? "批次步骤领取策略（Batch Claim 配置）" : "Batch Step Claim Policy (Batch Claim)"}
              </div>
              <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {editStepConfigs.map((st, idx) => (
                  <div
                    key={st.stepId}
                    className="grid grid-cols-1 items-center gap-2.5 rounded-xl border border-cedar-separator bg-cedar-bg p-3 sm:grid-cols-12"
                  >
                    <div className="sm:col-span-4">
                      <div className="text-xs font-semibold text-cedar-ink">{st.stepName}</div>
                      <div className="text-[11px] text-cedar-muted">
                        {st.batchName} · {st.stepKind}
                      </div>
                    </div>
                    <div className="sm:col-span-4">
                      <div className="mb-1 text-[10px] text-cedar-subtle">{isZh ? "领取模式" : "Claim Mode"}</div>
                      <CedarSelect
                        size="sm"
                        className="w-full"
                        value={st.claimMode}
                        onChange={val =>
                          setEditStepConfigs(prev =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, claimMode: val as "single" | "batch_reserve" } : item,
                            ),
                          )
                        }
                        options={[
                          { value: "single", label: isZh ? "逐条领取 (Single)" : "Single Claim" },
                          { value: "batch_reserve", label: isZh ? "批量领取 (Batch Claim)" : "Batch Claim" },
                        ]}
                      />
                    </div>
                    <div className="sm:col-span-4">
                      <div className="mb-1 text-[10px] text-cedar-subtle">
                        {isZh ? "单次批量领取上限 (1–100)" : "Batch Claim Limit (1–100)"}
                      </div>
                      <Input
                        type="number"
                        min={1}
                        max={100}
                        value={String(st.maxReserved)}
                        onChange={e => {
                          const parsed = Number(e.target.value);
                          setEditStepConfigs(prev =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, maxReserved: Number.isNaN(parsed) ? 1 : parsed } : item,
                            ),
                          );
                        }}
                        className="w-full"
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </ModalDialog>

      {/* Admin Reassign Attempt Modal */}
      <ModalDialog
        open={Boolean(reassignTarget)}
        title={
          isZh
            ? `改派任务 · ${reassignTarget?.stable_sample_key ?? ""}`
            : `Reassign Task · ${reassignTarget?.stable_sample_key ?? ""}`
        }
        subtitle={
          isZh
            ? "将当前步骤任务指定给特定成员，或留空放回公共领取池。"
            : "Designate a specific workspace member, or clear to return the attempt to the shared pool."
        }
        onClose={() => setReassignTarget(null)}
        footer={
          <>
            <Button size="sm" variant="ghost" onPress={() => setReassignTarget(null)} isDisabled={actionBusy}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button size="sm" variant="primary" isDisabled={actionBusy} onPress={() => void handleConfirmReassign()}>
              {isZh ? "确认改派" : "Confirm Reassign"}
            </Button>
          </>
        }
      >
        <div className="space-y-2">
          <label className="text-xs font-semibold text-cedar-muted">
            {isZh ? "目标执行人" : "Target Assignee"}
          </label>
          <CedarSelect
            className="w-full"
            value={reassignUserId}
            onChange={setReassignUserId}
            placeholder={isZh ? "不指定（放回公共队列）" : "Unassigned (shared pool)"}
            options={reassignMembers.map(m => ({ value: m.user_id, label: m.username }))}
          />
        </div>
      </ModalDialog>

      {/* Admin Cancel Work Item Modal */}
      <ModalDialog
        open={Boolean(cancelTarget)}
        title={
          isZh
            ? `取消工作项 · ${cancelTarget?.stable_sample_key ?? ""}`
            : `Cancel Work Item · ${cancelTarget?.stable_sample_key ?? ""}`
        }
        subtitle={
          isZh
            ? "取消后该样本将退出当前批次流转，请填写取消原因留痕。"
            : "Cancelling removes this work item from active workflow steps. Provide a reason for audit."
        }
        onClose={() => setCancelTarget(null)}
        footer={
          <>
            <Button size="sm" variant="ghost" onPress={() => setCancelTarget(null)} isDisabled={actionBusy}>
              {isZh ? "返回" : "Back"}
            </Button>
            <Button
              size="sm"
              variant="danger"
              isDisabled={actionBusy || !cancelReason.trim()}
              onPress={() => void handleConfirmCancelWorkItem()}
            >
              {isZh ? "确认取消工作项" : "Confirm Cancel"}
            </Button>
          </>
        }
      >
        <div className="space-y-2">
          <label className="text-xs font-semibold text-cedar-muted">
            {isZh ? "取消原因（必填）" : "Cancellation Reason (required)"}
          </label>
          <Input
            value={cancelReason}
            onChange={e => setCancelReason(e.target.value)}
            placeholder={isZh ? "例如：音频损坏 / 重复样本" : "e.g. Corrupted audio / duplicate sample"}
            className="w-full"
          />
        </div>
      </ModalDialog>
    </div>
  );
}
