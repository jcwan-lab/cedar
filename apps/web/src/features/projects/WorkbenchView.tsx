import { useEffect, useState } from "react";
import { Button, Card, Chip, Input, TextArea } from "@heroui/react";
import { Check, FolderKanban, Play, RotateCcw, Save, Send } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { fetchWorkspaceTemplates } from "../../core/api/templates";
import {
  claimNextAttempt,
  fetchBatchSteps,
  fetchProjectBatches,
  fetchWorkspaceProjects,
  saveAttemptDraftApi,
  submitAnnotationApi,
  submitReviewApi,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { TemplateVersion } from "../../core/types/templates";
import type { BatchStep, BatchSummary, ProjectSummary, StepAttempt } from "../../core/types/workflow";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";

interface WorkbenchViewProps {
  workspaceId: string;
  locale: Locale;
}

export function WorkbenchView({ workspaceId, locale }: WorkbenchViewProps) {
  const isZh = locale === "zh-CN";
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState("");
  const [steps, setSteps] = useState<BatchStep[]>([]);
  const [selectedStepId, setSelectedStepId] = useState("");
  const [templateVerMap, setTemplateVerMap] = useState<Map<string, TemplateVersion>>(new Map());

  const [activeAttempt, setActiveAttempt] = useState<StepAttempt | null>(null);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [graphValue, setGraphValue] = useState<DialogueGraph | null>(null);
  const [draftVersion, setDraftVersion] = useState<number>(0);
  const [returnReason, setReturnReason] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([fetchWorkspaceProjects(workspaceId), fetchWorkspaceTemplates(workspaceId)]).then(
      ([pRes, tRes]) => {
        if (pRes.ok) {
          setProjects(pRes.data);
          if (pRes.data[0]) setSelectedProjectId(pRes.data[0].id);
        }
        if (tRes.ok) {
          const map = new Map<string, TemplateVersion>();
          for (const tpl of tRes.data) {
            for (const ver of tpl.versions) map.set(ver.id, ver);
          }
          setTemplateVerMap(map);
        }
      },
    );
  }, [workspaceId]);

  useEffect(() => {
    if (!selectedProjectId) return;
    void fetchProjectBatches(workspaceId, selectedProjectId).then(res => {
      if (res.ok) {
        setBatches(res.data);
        setSelectedBatchId(res.data[0]?.id ?? "");
      }
    });
  }, [workspaceId, selectedProjectId]);

  useEffect(() => {
    if (!selectedBatchId) {
      setSteps([]);
      setSelectedStepId("");
      return;
    }
    void fetchBatchSteps(workspaceId, selectedBatchId).then(res => {
      if (res.ok) {
        setSteps(res.data);
        setSelectedStepId(res.data[0]?.id ?? "");
      }
    });
  }, [workspaceId, selectedBatchId]);

  const currentBatch = batches.find(b => b.id === selectedBatchId) ?? null;
  const currentTemplateVer = currentBatch ? templateVerMap.get(currentBatch.template_version_id) ?? null : null;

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

  async function handleClaimNext(batchId = selectedBatchId, stepId = selectedStepId) {
    if (!batchId || !stepId) return;
    setError(null);
    setStatusMsg(null);
    const res = await claimNextAttempt(workspaceId, batchId, stepId, `claim-${Date.now()}`);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to claim task");
      return;
    }
    if (!res.data || res.data.attempts.length === 0) {
      setActiveAttempt(null);
      setStatusMsg(isZh ? "当前队列暂无可领取的待办样本。" : "No ready tasks available in this queue.");
      return;
    }
    hydrateAttempt(res.data.attempts[0]);
  }

  function buildSubmissionPayload(): Record<string, unknown> {
    if (graphValue) return { graph: graphValue };
    const schemaProps = (currentTemplateVer?.annotation_schema?.properties ?? {}) as Record<
      string,
      { type?: string }
    >;
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(formValues)) {
      const t = schemaProps[k]?.type;
      if (t === "number" || t === "integer") out[k] = v === "" ? null : Number(v);
      else out[k] = v;
    }
    return out;
  }

  async function handleSaveDraft() {
    if (!activeAttempt) return;
    setError(null);
    const res = await saveAttemptDraftApi(
      workspaceId,
      activeAttempt.id,
      buildSubmissionPayload(),
      draftVersion,
      activeAttempt.lease_generation,
      `draft-${Date.now()}`,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to save draft");
      return;
    }
    setDraftVersion(res.data.version);
    setStatusMsg(isZh ? `草稿已保存（版本 v${res.data.version}）` : `Draft saved (v${res.data.version})`);
  }

  async function handleSubmit() {
    if (!activeAttempt) return;
    setError(null);
    const res = await submitAnnotationApi(
      workspaceId,
      activeAttempt.id,
      buildSubmissionPayload(),
      activeAttempt.lease_generation,
      draftVersion > 0 ? draftVersion : null,
      `sub-${Date.now()}`,
    );
    if (!res.ok) {
      setError(res.error?.message ?? "Submit failed");
      return;
    }
    setStatusMsg(isZh ? "标注已提交，正在领取下一条..." : "Submitted! Loading next task...");
    setActiveAttempt(null);
    await handleClaimNext();
  }

  async function handleReview(approved: boolean) {
    if (!activeAttempt) return;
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
      setError(res.error?.message ?? "Review decision failed");
      return;
    }
    setReturnReason("");
    setActiveAttempt(null);
    setStatusMsg(approved ? (isZh ? "审核已通过" : "Approved!") : isZh ? "已退回返工" : "Returned for rework");
  }

  const batchColumns: TableColumnDef<BatchSummary>[] = [
    {
      key: "name",
      header: isZh ? "批次名称" : "Batch",
      render: b => (
        <div className="flex items-center gap-2">
          <FolderKanban className="h-4 w-4 text-cedar-primary" />
          <div>
            <div className="font-semibold text-cedar-ink">{b.name}</div>
            <div className="text-xs text-cedar-subtle">{b.id.slice(0, 8)}</div>
          </div>
        </div>
      ),
    },
    {
      key: "template",
      header: isZh ? "绑定模板版本" : "Template Version",
      render: b => {
        const tv = templateVerMap.get(b.template_version_id);
        return (
          <Chip size="sm" variant="soft" color="accent">
            {tv ? `v${tv.version} · ${tv.renderer_key}` : b.template_version_id.slice(0, 8)}
          </Chip>
        );
      },
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: b => (
        <Button
          size="sm"
          variant={b.id === selectedBatchId ? "primary" : "secondary"}
          onPress={() => {
            setSelectedBatchId(b.id);
            setActiveAttempt(null);
          }}
        >
          <Play className="h-3.5 w-3.5" />
          {b.id === selectedBatchId ? (isZh ? "已选中" : "Selected") : isZh ? "进入队列" : "Open Queue"}
        </Button>
      ),
    },
  ];

  const annSchemaProps = Object.entries(
    (currentTemplateVer?.annotation_schema?.properties ?? {}) as Record<
      string,
      { type?: string; enum?: string[] }
    >,
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "项目标注工作台 (Projects)" : "Annotation Workbench"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "支持并发租约领取、表单与对话图可视化编辑、草稿自动保护以及多步审核退回。"
              : "Lease-protected task claiming, dynamic form & dialogue graph editing, shared drafts, and review workflows."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <CedarSelect
            className="min-w-[160px]"
            value={selectedProjectId}
            onChange={val => {
              setSelectedProjectId(val);
              setActiveAttempt(null);
            }}
            options={projects.map(p => ({ value: p.id, label: p.name }))}
          />
          {steps.length > 0 && (
            <CedarSelect
              className="min-w-[160px]"
              value={selectedStepId}
              onChange={setSelectedStepId}
              options={steps.map(s => ({ value: s.id, label: `${s.name} (${s.kind})` }))}
            />
          )}
          <Button
            variant="primary"
            size="sm"
            isDisabled={!selectedBatchId || !selectedStepId}
            onPress={() => void handleClaimNext()}
          >
            <Play className="h-4 w-4" />
            {isZh ? "领取下一条任务" : "Claim Next Task"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {statusMsg && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
          {statusMsg}
        </div>
      )}

      {activeAttempt ? (
        <Card className="rounded-2xl border border-cedar-border bg-white p-2 shadow-sm">
          <Card.Header className="flex flex-wrap items-center justify-between gap-3 border-b border-cedar-separator px-5 py-4">
            <div className="flex items-center gap-2.5">
              <Chip size="sm" variant="soft" color="accent">
                {activeAttempt.stable_sample_key}
              </Chip>
              <Chip size="sm" variant="soft">
                Round {activeAttempt.round} · {activeAttempt.step_kind}
              </Chip>
              {activeAttempt.return_reason && (
                <Chip size="sm" variant="soft" color="warning">
                  {isZh ? `退回原因：${activeAttempt.return_reason}` : `Returned: ${activeAttempt.return_reason}`}
                </Chip>
              )}
            </div>
            <div className="flex items-center gap-2">
              {activeAttempt.step_kind === "annotate" && (
                <>
                  <Button size="sm" variant="secondary" onPress={() => void handleSaveDraft()}>
                    <Save className="h-3.5 w-3.5" />
                    {isZh ? "保存草稿" : "Save Draft"}
                  </Button>
                  <Button size="sm" variant="primary" onPress={() => void handleSubmit()}>
                    <Send className="h-3.5 w-3.5" />
                    {isZh ? "提交标注" : "Submit"}
                  </Button>
                </>
              )}
            </div>
          </Card.Header>

          <Card.Content className="space-y-5 p-5">
            {Object.keys(activeAttempt.input_payload).length > 0 && (
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-4 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "待标注输入材料" : "Input Sample"}
                </div>
                <StructuredFields data={activeAttempt.input_payload} />
              </div>
            )}

            {graphValue ? (
              <DialogueGraphEditor
                graph={graphValue}
                onChange={setGraphValue}
                locale={locale}
                readOnly={activeAttempt.step_kind === "review"}
              />
            ) : (
              <div className="space-y-4">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "标注表单" : "Annotation Form"}
                </div>
                {(annSchemaProps.length > 0
                  ? annSchemaProps
                  : Object.keys(formValues).map(
                      k => [k, { type: "string", enum: undefined as string[] | undefined }] as [string, { type?: string; enum?: string[] }],
                    )
                ).map(([key, def]) => (
                  <div key={key} className="space-y-1.5">
                    <label className="text-xs font-semibold text-cedar-ink">{key}</label>
                    {def.enum ? (
                      <CedarSelect
                        className="w-full"
                        disabled={activeAttempt.step_kind === "review"}
                        value={formValues[key] ?? ""}
                        onChange={val => setFormValues(prev => ({ ...prev, [key]: val }))}
                        placeholder={isZh ? "请选择..." : "Select..."}
                        options={def.enum.map(opt => ({ value: opt, label: opt }))}
                      />
                    ) : def.type === "number" || def.type === "integer" ? (
                      <Input
                        type="number"
                        disabled={activeAttempt.step_kind === "review"}
                        value={formValues[key] ?? ""}
                        onChange={e => setFormValues(prev => ({ ...prev, [key]: e.target.value }))}
                        className="w-full"
                      />
                    ) : (
                      <TextArea
                        rows={3}
                        disabled={activeAttempt.step_kind === "review"}
                        value={formValues[key] ?? ""}
                        onChange={e => setFormValues(prev => ({ ...prev, [key]: e.target.value }))}
                        placeholder={isZh ? `请输入 ${key}...` : `Enter ${key}...`}
                        className="w-full"
                      />
                    )}
                  </div>
                ))}
              </div>
            )}

            {activeAttempt.step_kind === "review" && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-cedar-separator bg-cedar-bg p-4">
                <Input
                  value={returnReason}
                  onChange={e => setReturnReason(e.target.value)}
                  placeholder={isZh ? "退回原因（退回时填写）..." : "Return reason (if rejecting)..."}
                  className="flex-1 min-w-[240px]"
                />
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="danger-soft" onPress={() => void handleReview(false)}>
                    <RotateCcw className="h-3.5 w-3.5" />
                    {isZh ? "退回返工" : "Return"}
                  </Button>
                  <Button size="sm" variant="primary" onPress={() => void handleReview(true)}>
                    <Check className="h-3.5 w-3.5" />
                    {isZh ? "审核通过" : "Approve"}
                  </Button>
                </div>
              </div>
            )}
          </Card.Content>
        </Card>
      ) : (
        <PaginatedTable
          rows={batches}
          rowKey={b => b.id}
          columns={batchColumns}
          locale={locale}
          searchPlaceholder={isZh ? "搜索批次名称..." : "Search batches..."}
          searchFilter={(b, q) => b.name.toLowerCase().includes(q)}
          emptyTitle={isZh ? "当前项目暂无批次" : "No batches in this project"}
        />
      )}
    </div>
  );
}
