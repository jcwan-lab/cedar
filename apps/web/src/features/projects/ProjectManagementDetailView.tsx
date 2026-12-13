import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import {
  ArrowLeft,
  ArrowRight,
  Ban,
  BarChart3,
  Clock,
  Download,
  Eye,
  FolderKanban,
  Layers,
  ListChecks,
  Plus,
  Search,
  Upload,
  UserCheck,
  Users,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import type { WorkspaceGroupRecord, WorkspaceMemberRecord } from "../../core/api/acl";
import {
  assignAttemptApi,
  cancelWorkItemApi,
  fetchProjectDetailsApi,
  fetchProjectMetricsApi,
  fetchProjectOverviewApi,
  type ProjectDataDetailRow,
  type ProjectDetails,
  type ProjectMetrics,
  type ProjectOverview,
  type ProjectRolesRecord,
  type ProjectTaskDetailRow,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { ProjectSummary } from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";
import { BatchImportModal } from "./BatchImportModal";
import { ProjectExportPanel } from "./ProjectExportPanel";

interface ProjectManagementDetailViewProps {
  workspaceId: string;
  project: ProjectSummary;
  locale: Locale;
  members: WorkspaceMemberRecord[];
  groups: WorkspaceGroupRecord[];
  roles: ProjectRolesRecord | null;
  onBack: () => void;
  onOpenNewBatch: () => void;
  onBindMemberRole: (userId: string, role: "annotator" | "reviewer") => Promise<void>;
  onBindGroupRole: (groupId: string, role: "annotator" | "reviewer") => Promise<void>;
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
  roles,
  onBack,
  onOpenNewBatch,
  onBindMemberRole,
  onBindGroupRole,
}: ProjectManagementDetailViewProps) {
  const isZh = locale === "zh-CN";
  const [activeTab, setActiveTab] = useState<ManagementTab>("overview");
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

  // Members binding
  const [memberSearch, setMemberSearch] = useState("");
  const [pickUserId, setPickUserId] = useState("");
  const [pickUserRole, setPickUserRole] = useState<"annotator" | "reviewer">("annotator");
  const [pickGroupId, setPickGroupId] = useState("");
  const [pickGroupRole, setPickGroupRole] = useState<"annotator" | "reviewer">("annotator");

  // Batch Sample Import modal
  const [importBatch, setImportBatch] = useState<{ id: string; name: string } | null>(null);

  // Admin task scheduling actions (reassign attempt / cancel work item)
  const [reassignTarget, setReassignTarget] = useState<ProjectTaskDetailRow | null>(null);
  const [reassignUserId, setReassignUserId] = useState<string>("");
  const [cancelTarget, setCancelTarget] = useState<ProjectTaskDetailRow | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [actionBusy, setActionBusy] = useState(false);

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

  // === Full-Page Read-Only Task / Data Inspector (triggered by 👁️ Eye button!) ===
  if (inspectingTask || inspectingData) {
    const sampleKey = inspectingTask?.stable_sample_key ?? inspectingData?.stable_sample_key ?? "";
    const batchName = inspectingTask?.batch_name ?? inspectingData?.batch_name ?? "";
    const statusVal = inspectingTask?.status ?? inspectingData?.current_status ?? "";
    const inputPayload = inspectingTask?.input_payload ?? inspectingData?.input_payload ?? {};
    const annotationPayload = inspectingTask?.annotation_payload ?? inspectingData?.latest_payload ?? {};
    const isGraph = isDialogueGraphPayload(annotationPayload);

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
            </div>
            <p className="text-xs text-cedar-muted">{project.description || project.id}</p>
          </div>
        </div>
        <Button size="sm" variant="primary" onPress={onOpenNewBatch}>
          <Plus className="h-4 w-4" />
          {isZh ? "新建批次 (Batch)" : "New Batch"}
        </Button>
      </div>

      {/* Page-Level Navigation Switch Bar: Overview | Details | Metrics | Export | Members */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-cedar-border bg-cedar-surface p-1.5">
        {(
          [
            ["overview", isZh ? "总览 (Overview)" : "Overview", <Layers className="h-4 w-4" />],
            ["details", isZh ? "任务与数据 (Tasks & Data)" : "Tasks & Data", <ListChecks className="h-4 w-4" />],
            ["metrics", isZh ? "效率指标 (Metrics)" : "Metrics", <BarChart3 className="h-4 w-4" />],
            ["export", isZh ? "导出与回归 (Export)" : "Export", <Download className="h-4 w-4" />],
            ["members", isZh ? "成员与角色" : "Members", <Users className="h-4 w-4" />],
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
          {/* KPI Strip */}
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
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-cedar-ink">{b.batch_name}</span>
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
                      <td colSpan={6} className="px-4 py-10 text-center text-cedar-subtle">
                        {isZh ? "没有匹配的任务记录" : "No matching task attempts"}
                      </td>
                    </tr>
                  ) : (
                    (details?.tasks ?? []).map(row => {
                      const canManage = row.status === "ready" || row.status === "in_progress";
                      return (
                        <tr key={row.attempt_id} className="border-b border-cedar-separator last:border-b-0 hover:bg-cedar-surface-subtle">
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
                        <Chip size="sm" variant="soft">{item.batch_name}</Chip>
                        <Chip size="sm" variant="soft" color={statusChipColor(item.current_status)}>
                          {item.current_status}
                        </Chip>
                      </div>
                      <Button size="sm" variant="secondary" onPress={() => setInspectingData(item)}>
                        <Eye className="h-3.5 w-3.5" />
                        {isZh ? "查看数据详情" : "View Data"}
                      </Button>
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

      {/* TAB 5: MEMBERS & ROLES */}
      {activeTab === "members" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3">
            <div className="relative max-w-sm">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
              <Input
                value={memberSearch}
                onChange={e => setMemberSearch(e.target.value)}
                placeholder={isZh ? "搜索成员或角色..." : "Search members or roles..."}
                className="w-full pl-8"
              />
            </div>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-4 space-y-3">
                <div className="text-xs font-semibold text-cedar-ink">{isZh ? "绑定成员角色" : "Assign Member Role"}</div>
                <div className="flex flex-wrap items-center gap-2">
                  <CedarSelect
                    size="sm"
                    className="flex-1 min-w-[140px]"
                    value={pickUserId}
                    onChange={setPickUserId}
                    placeholder={isZh ? "选择成员..." : "Select member..."}
                    options={members.map(m => ({ value: m.user_id, label: m.username }))}
                  />
                  <CedarSelect
                    size="sm"
                    value={pickUserRole}
                    onChange={v => setPickUserRole(v as "annotator" | "reviewer")}
                    options={[
                      { value: "annotator", label: "Annotator" },
                      { value: "reviewer", label: "Reviewer" },
                    ]}
                  />
                  <Button size="sm" variant="primary" isDisabled={!pickUserId} onPress={() => void onBindMemberRole(pickUserId, pickUserRole)}>
                    {isZh ? "绑定" : "Bind"}
                  </Button>
                </div>
                <div className="space-y-1.5">
                  {(roles?.member_roles ?? [])
                    .filter(mr => {
                      const uname = members.find(m => m.user_id === mr.user_id)?.username ?? mr.user_id;
                      return !memberSearch.trim() || uname.toLowerCase().includes(memberSearch.trim().toLowerCase()) || mr.role.includes(memberSearch.trim().toLowerCase());
                    })
                    .map(mr => (
                      <div key={`${mr.user_id}-${mr.role}`} className="flex items-center justify-between rounded-lg bg-cedar-surface px-3 py-1.5 text-xs border border-cedar-separator">
                        <span className="font-medium text-cedar-ink">
                          {members.find(m => m.user_id === mr.user_id)?.username ?? mr.user_id.slice(0, 8)}
                        </span>
                        <Chip size="sm" variant="soft" color="accent">{mr.role}</Chip>
                      </div>
                    ))}
                </div>
              </div>

              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-4 space-y-3">
                <div className="text-xs font-semibold text-cedar-ink">{isZh ? "绑定用户组角色" : "Assign Group Role"}</div>
                <div className="flex flex-wrap items-center gap-2">
                  <CedarSelect
                    size="sm"
                    className="flex-1 min-w-[140px]"
                    value={pickGroupId}
                    onChange={setPickGroupId}
                    placeholder={isZh ? "选择用户组..." : "Select group..."}
                    options={groups.map(g => ({ value: g.id, label: g.name }))}
                  />
                  <CedarSelect
                    size="sm"
                    value={pickGroupRole}
                    onChange={v => setPickGroupRole(v as "annotator" | "reviewer")}
                    options={[
                      { value: "annotator", label: "Annotator" },
                      { value: "reviewer", label: "Reviewer" },
                    ]}
                  />
                  <Button size="sm" variant="primary" isDisabled={!pickGroupId} onPress={() => void onBindGroupRole(pickGroupId, pickGroupRole)}>
                    {isZh ? "绑定" : "Bind"}
                  </Button>
                </div>
                <div className="space-y-1.5">
                  {(roles?.group_roles ?? []).map(gr => (
                    <div key={`${gr.group_id}-${gr.role}`} className="flex items-center justify-between rounded-lg bg-cedar-surface px-3 py-1.5 text-xs border border-cedar-separator">
                      <span className="font-medium text-cedar-ink">
                        {groups.find(g => g.id === gr.group_id)?.name ?? gr.group_id.slice(0, 8)}
                      </span>
                      <Chip size="sm" variant="soft">{gr.role}</Chip>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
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
            options={members.map(m => ({ value: m.user_id, label: m.username }))}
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
