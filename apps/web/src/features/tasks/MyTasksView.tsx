import { useEffect, useMemo, useState } from "react";
import { Button, Card, Chip, Input, TextArea } from "@heroui/react";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  FolderKanban,
  Play,
  RotateCcw,
  Save,
  Search,
  Send,
} from "lucide-react";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import {
  claimNextAttempt,
  fetchMyTaskProjects,
  saveAttemptDraftApi,
  submitAnnotationApi,
  submitReviewApi,
  type MyTaskBatchSummary,
  type MyTaskProject,
  type MyTaskStepSummary,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { StepAttempt } from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";

interface MyTasksViewProps {
  workspaceId: string;
  locale: Locale;
}

interface ActiveQueueSelection {
  project: MyTaskProject;
  batch: MyTaskBatchSummary;
  step: MyTaskStepSummary;
}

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

export function MyTasksView({ workspaceId, locale }: MyTasksViewProps) {
  const isZh = locale === "zh-CN";
  const [projects, setProjects] = useState<MyTaskProject[]>([]);
  const [expandedProjects, setExpandedProjects] = useState<Record<string, boolean>>({});
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 6;

  const [activeQueue, setActiveQueue] = useState<ActiveQueueSelection | null>(null);
  const [activeAttempt, setActiveAttempt] = useState<StepAttempt | null>(null);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [graphValue, setGraphValue] = useState<DialogueGraph | null>(null);
  const [draftVersion, setDraftVersion] = useState(0);
  const [returnReason, setReturnReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadQueues() {
    setError(null);
    const res = await fetchMyTaskProjects(workspaceId);
    if (res.ok) {
      setProjects(res.data);
      setExpandedProjects(prev => {
        if (Object.keys(prev).length > 0 || res.data.length === 0) return prev;
        return { [res.data[0].project_id]: true };
      });
    } else {
      setError(res.error?.message ?? "Failed to load task queues");
    }
  }

  useEffect(() => {
    void loadQueues();
  }, [workspaceId]);

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      p =>
        p.project_name.toLowerCase().includes(q) ||
        p.batches.some(
          b =>
            b.name.toLowerCase().includes(q) ||
            b.template_name.toLowerCase().includes(q) ||
            b.steps.some(s => s.name.toLowerCase().includes(q)),
        ),
    );
  }, [projects, search]);

  const totalPages = Math.max(1, Math.ceil(filteredProjects.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const visibleProjects = filteredProjects.slice((safePage - 1) * pageSize, safePage * pageSize);

  function toggleProject(projectId: string) {
    setExpandedProjects(prev => ({ ...prev, [projectId]: !prev[projectId] }));
  }

  function hydrateAttempt(attempt: StepAttempt) {
    setActiveAttempt(attempt);
    setDraftVersion(attempt.draft?.version ?? 0);
    const initial = attempt.draft?.payload ?? attempt.input_revision_payload ?? {};
    if (initial && typeof initial === "object" && "graph" in initial && initial.graph) {
      setGraphValue(initial.graph as DialogueGraph);
      setFormValues({});
    } else {
      setGraphValue(null);
      const next: Record<string, string> = {};
      for (const [k, v] of Object.entries(initial)) {
        next[k] = v === null || v === undefined ? "" : String(v);
      }
      setFormValues(next);
    }
  }

  async function handleEnterAndClaim(queue: ActiveQueueSelection) {
    setError(null);
    setNotice(null);
    setActiveQueue(queue);
    const res = await claimNextAttempt(workspaceId, queue.batch.id, queue.step.id, `task-claim-${Date.now()}`);
    if (!res.ok) {
      setError(res.error?.message ?? "Unable to claim task");
      setActiveAttempt(null);
      return;
    }
    if (!res.data || res.data.attempts.length === 0) {
      setActiveAttempt(null);
      setNotice(isZh ? "该步骤队列暂无待处理任务。" : "No ready items remaining in this queue.");
      return;
    }
    hydrateAttempt(res.data.attempts[0]);
  }

  function buildPayload(): Record<string, unknown> {
    if (graphValue) return { graph: graphValue };
    const schemaProps = (activeQueue?.batch.annotation_schema?.properties ?? {}) as Record<
      string,
      { type?: string }
    >;
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(formValues)) {
      const t = schemaProps[k]?.type;
      out[k] = t === "number" || t === "integer" ? (v === "" ? null : Number(v)) : v;
    }
    return out;
  }

  async function handleSaveDraft() {
    if (!activeAttempt) return;
    setError(null);
    const res = await saveAttemptDraftApi(
      workspaceId,
      activeAttempt.id,
      buildPayload(),
      draftVersion,
      activeAttempt.lease_generation,
      `draft-${Date.now()}`,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to save draft");
      return;
    }
    setDraftVersion(res.data.version);
    setNotice(isZh ? `草稿已保存 (v${res.data.version})` : `Draft saved (v${res.data.version})`);
  }

  async function handleSubmit() {
    if (!activeAttempt || !activeQueue) return;
    setError(null);
    const res = await submitAnnotationApi(
      workspaceId,
      activeAttempt.id,
      buildPayload(),
      activeAttempt.lease_generation,
      draftVersion > 0 ? draftVersion : null,
      `sub-${Date.now()}`,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Submit failed");
      return;
    }
    await handleEnterAndClaim(activeQueue);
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
    await handleEnterAndClaim(activeQueue);
    await loadQueues();
  }

  // Active Focus Workbench for the selected task step
  if (activeQueue && activeAttempt) {
    const isGateStep = activeAttempt.step_kind === "review" || activeAttempt.step_kind === "acceptance";
    const meta = stepKindMeta(activeAttempt.step_kind, isZh);
    const annProps = Object.entries(
      (activeQueue.batch.annotation_schema?.properties ?? {}) as Record<
        string,
        { type?: string; enum?: string[] }
      >,
    );
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                setActiveQueue(null);
                setActiveAttempt(null);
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
              <div className="flex items-center gap-1.5 text-xs text-cedar-muted">
                <span>{activeQueue.step.name}</span>
                <Chip size="sm" variant="soft" color={meta.color}>
                  {meta.label}
                </Chip>
              </div>
            </div>
          </div>
          {!isGateStep && (
            <div className="flex items-center gap-2">
              <Button size="sm" variant="secondary" onPress={() => void handleSaveDraft()}>
                <Save className="h-3.5 w-3.5" />
                {isZh ? "保存草稿" : "Save Draft"}
              </Button>
              <Button size="sm" variant="primary" onPress={() => void handleSubmit()}>
                <Send className="h-3.5 w-3.5" />
                {isZh ? "提交并继续下一条" : "Submit & Next"}
              </Button>
            </div>
          )}
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}
        {notice && (
          <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
            {notice}
          </div>
        )}

        <Card className="rounded-2xl border border-cedar-border bg-white p-2 shadow-sm">
          <Card.Header className="flex flex-wrap items-center gap-2 border-b border-cedar-separator px-5 py-3.5">
            <Chip size="sm" variant="soft" color="accent">
              {activeAttempt.stable_sample_key}
            </Chip>
            <Chip size="sm" variant="soft">
              Round {activeAttempt.round}
            </Chip>
            {activeAttempt.return_reason && (
              <Chip size="sm" variant="soft" color="warning">
                {isZh ? `退回原因：${activeAttempt.return_reason}` : `Returned: ${activeAttempt.return_reason}`}
              </Chip>
            )}
          </Card.Header>
          <Card.Content className="space-y-5 p-5">
            {Object.keys(activeAttempt.input_payload).length > 0 && (
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-4 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "输入样本内容" : "Input Sample"}
                </div>
                <StructuredFields data={activeAttempt.input_payload} />
              </div>
            )}

            {graphValue ? (
              <DialogueGraphEditor
                graph={graphValue}
                onChange={setGraphValue}
                locale={locale}
                readOnly={isGateStep}
              />
            ) : (
              <div className="space-y-4">
                {(annProps.length > 0
                  ? annProps
                  : Object.keys(formValues).map(
                      k =>
                        [k, { type: "string", enum: undefined as string[] | undefined }] as [
                          string,
                          { type?: string; enum?: string[] },
                        ],
                    )
                ).map(([key, def]) => (
                  <div key={key} className="space-y-1.5">
                    <label className="text-xs font-semibold text-cedar-ink">{key}</label>
                    {def.enum ? (
                      <select
                        className="cedar-select w-full"
                        disabled={isGateStep}
                        value={formValues[key] ?? ""}
                        onChange={e => setFormValues(prev => ({ ...prev, [key]: e.target.value }))}
                      >
                        <option value="">{isZh ? "请选择..." : "Select..."}</option>
                        {def.enum.map(opt => (
                          <option key={opt} value={opt}>
                            {opt}
                          </option>
                        ))}
                      </select>
                    ) : def.type === "number" || def.type === "integer" ? (
                      <Input
                        type="number"
                        disabled={isGateStep}
                        value={formValues[key] ?? ""}
                        onChange={e => setFormValues(prev => ({ ...prev, [key]: e.target.value }))}
                        className="w-full"
                      />
                    ) : (
                      <TextArea
                        rows={3}
                        disabled={isGateStep}
                        value={formValues[key] ?? ""}
                        onChange={e => setFormValues(prev => ({ ...prev, [key]: e.target.value }))}
                        className="w-full"
                      />
                    )}
                  </div>
                ))}
              </div>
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
            placeholder={isZh ? "搜索项目、批次或步骤..." : "Search project, batch, or step..."}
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

      {visibleProjects.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[#dcd8ec] bg-white px-6 py-12 text-center">
          <div className="text-sm font-semibold text-cedar-ink">
            {isZh ? "暂无分配给你的项目任务" : "No assigned projects yet"}
          </div>
          <p className="mt-1 text-xs text-cedar-muted">
            {isZh
              ? "当项目管理员将你或你所在的人员组分配到项目角色后，任务队列会自动出现在这里。"
              : "Once assigned to a project role, your queues will appear here."}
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
                className="overflow-hidden rounded-2xl border border-[#e7e4f3] bg-white shadow-xs transition-all"
              >
                {/* Level 1: Project Header Row (Click to Expand / Collapse) */}
                <button
                  type="button"
                  onClick={() => toggleProject(project.project_id)}
                  className="flex w-full flex-wrap items-center justify-between gap-4 px-5 py-4 text-left hover:bg-[#faf9fc] transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#eef2ff] text-[#6366f1]">
                      {isExpanded ? (
                        <ChevronDown className="h-4 w-4" />
                      ) : (
                        <ChevronRight className="h-4 w-4" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <FolderKanban className="h-4 w-4 text-[#6366f1] shrink-0" />
                        <span className="truncate font-semibold text-[#1e1b2e]">{project.project_name}</span>
                        {project.roles.map(role => (
                          <Chip key={role} size="sm" variant="soft" color={role === "reviewer" ? "warning" : "accent"}>
                            {role}
                          </Chip>
                        ))}
                      </div>
                      <div className="mt-0.5 text-xs text-[#64607a]">
                        {project.batches.length} {isZh ? "个批次" : "batches"} · {allSteps.length}{" "}
                        {isZh ? "个任务步骤" : "steps"}
                      </div>
                    </div>
                  </div>

                  {/* Project-level aggregate status summary (no assignees!) */}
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
                                  className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#eceaf4] bg-white px-4 py-3"
                                >
                                  {/* Step Identity */}
                                  <div className="flex items-center gap-2.5 min-w-[180px]">
                                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#f3f1f8] text-xs font-semibold text-[#64607a]">
                                      {step.step_order}
                                    </span>
                                    <div>
                                      <div className="flex items-center gap-1.5">
                                        <span className="text-sm font-medium text-[#1e1b2e]">{step.name}</span>
                                        <Chip size="sm" variant="soft" color={meta.color}>
                                          {meta.label}
                                        </Chip>
                                      </div>
                                    </div>
                                  </div>

                                  {/* Step Status Progress Bar & Counts (NO assignee shown) */}
                                  <div className="flex-1 min-w-[240px] max-w-md space-y-1.5">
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

                                  {/* Action Button */}
                                  <Button
                                    size="sm"
                                    variant={hasWork ? "primary" : "secondary"}
                                    onPress={() => void handleEnterAndClaim({ project, batch, step })}
                                  >
                                    <Play className="h-3.5 w-3.5" />
                                    {meta.actionLabel}
                                  </Button>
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

      {/* Pagination Footer for Projects */}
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
