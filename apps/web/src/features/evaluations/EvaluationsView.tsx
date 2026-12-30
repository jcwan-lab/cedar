import { useRegistryChange } from "../navigator/PageState";
import { usePageLayer } from "../navigator/PageState";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button, Chip, Input, Tabs } from "@heroui/react";
import { Activity, ArrowLeft, BarChart3, Box, Cpu, Download, ExternalLink, Play, Plus, RotateCcw, Square } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import { SampleComparison } from "./SampleComparison";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import type { EvaluationSelection } from "../../core/types/navigator";
import { fetchDatasetVersions } from "../../core/api/datasets";
import { fetchWorkspaceTemplates } from "../../core/api/templates";
import {
  cancelEvaluation,
  compareEvaluationRunsApi,
  createEvaluationRun,
  getEvaluationReport,
  listEvaluationRuns,
  listModels,
  listRunners,
  rerunEvaluation,
} from "../../core/api/evaluation";
import { EVALUATION_RUN_STATUSES, type Locale } from "../../core/enums";
import type { DatasetVersionListItem } from "../../core/types/datasets";
import type {
  EvaluationCompareResult,
  EvaluationPrediction,
  EvaluationReport,
  EvaluationRunSummary,
  ModelSummary,
  RunnerSummary,
} from "../../core/types/evaluation";
import type { TemplateItem } from "../../core/types/templates";
import { ArgoPipelinePanel } from "./ArgoPipelinePanel";
import { ModelsRegistryTab } from "./ModelsRegistryTab";
import { RunnersRegistryTab } from "./RunnersRegistryTab";

interface EvaluationsViewProps {
  onSelection?: (value: EvaluationSelection | null) => void;
  workspaceId: string;
  locale: Locale;
}

const ALERT_LABELS: Record<Locale, Record<string, string>> = {
  en: {
    "eval.alert.missing_prediction": "Missing prediction for sample",
    "eval.alert.duplicate_prediction": "Duplicate prediction for sample",
    "eval.alert.unexpected_sample": "Unexpected out-of-scope sample",
    "evaluations.access_revoked": "Test dataset folder access was revoked before Argo submission",
  },
  "zh-CN": {
    "eval.alert.missing_prediction": "缺失预测结果的样本",
    "eval.alert.duplicate_prediction": "存在重复预测的样本",
    "eval.alert.unexpected_sample": "预测包含测试集外样本",
    "evaluations.access_revoked": "提交 Argo 前测试集目录访问权限已被撤回",
  },
};

function statusChipColor(status: string): "success" | "danger" | "warning" | "accent" | "default" {
  if (status === "succeeded") return "success";
  if (status === "failed") return "danger";
  if (status === "running" || status === "submitted" || status === "collecting") return "accent";
  if (status === "queued" || status === "cancelling") return "warning";
  return "default";
}

function canRerun(run: EvaluationRunSummary): boolean {
  const { SUCCEEDED, FAILED, CANCELLED } = EVALUATION_RUN_STATUSES;
  return run.status === SUCCEEDED || run.status === FAILED || run.status === CANCELLED;
}

function comparisonOption(run: EvaluationRunSummary) {
  const snap = run.request_snapshot;
  const version = snap.dataset_version_number == null ? run.dataset_version_id.slice(0, 8) : `v${snap.dataset_version_number}`;
  const modelVersion = snap.model_version_label ?? run.model_version_id.slice(0, 8);
  return {
    value: run.id,
    label: `${snap.dataset_name ?? "Dataset"} ${version} · ${snap.model_name ?? "Model"} ${modelVersion} · #${run.id.slice(0, 8)}`,
  };
}

export function EvaluationsView({ workspaceId, locale, onSelection }: EvaluationsViewProps) {
  const isZh = locale === "zh-CN";
  const [testVersions, setTestVersions] = useState<DatasetVersionListItem[]>([]);
  const [runners, setRunners] = useState<RunnerSummary[]>([]);
  const [models, setModels] = useState<ModelSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [runs, setRuns] = useState<EvaluationRunSummary[]>([]);
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [activeRunView, setActiveRunView] = useState<{
    runId: string;
    tab: "pipeline" | "outputs";
    attemptId?: string;
    autoTrigger: boolean;
  } | null>(null);
  const outputRequest = useRef(0);
  useEffect(() => {
    const run = runs.find(item => item.id === activeRunView?.runId);
    onSelection?.(run && activeRunView ? {
      task_id: run.id,
      attempt_id: activeRunView.tab === "outputs"
        ? activeRunView.attemptId ?? (report?.run.id === run.id ? report.attempt.id : run.latest_attempt?.id ?? null)
        : run.latest_attempt?.id ?? null,
    } : null);
    return () => onSelection?.(null);
  }, [activeRunView, runs, report, onSelection]);
  const [deepLinkHandled, setDeepLinkHandled] = useState(false);

  // Create Evaluation Modal (dynamic Runner input_schema form — ZERO JSON!)
  const [createOpen, setCreateOpen] = useState(false);
  const [datasetVersionId, setDatasetVersionId] = useState("");
  const [modelVersionId, setModelVersionId] = useState("");
  const [runnerVersionId, setRunnerVersionId] = useState("");
  const [runnerInputValues, setRunnerInputValues] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  // Compare Runs modal state
  const [compareOpen, setCompareOpen] = useState(false);
  usePageLayer(activeRunView ? {view:activeRunView.tab} : null);
  usePageLayer(createOpen ? {
    view: "evaluation_form",
    dataset_version_id: datasetVersionId || undefined,
    model_version_id: modelVersionId || undefined,
    runner_version_id: runnerVersionId || undefined,
  } : null, undefined, 3);
  const [compareLeftId, setCompareLeftId] = useState("");
  const [compareRightId, setCompareRightId] = useState("");
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareResult, setCompareResult] = useState<EvaluationCompareResult | null>(null);

  const compared = [compareLeftId, compareRightId].flatMap(id => {
    const attempt = runs.find(run => run.id === id)?.latest_attempt?.id;
    return attempt ? [{ task_id: id, attempt_id: attempt }] : [];
  });
  usePageLayer(compareOpen ? {
    view: "compare", pair: compared.length === 2 && compareLeftId !== compareRightId ? compared : [],
  } : null, undefined, 4);
  const comparisonRequest = useRef(0);
  const compareOptions = useMemo(
    () => runs.filter(run => run.status === EVALUATION_RUN_STATUSES.SUCCEEDED).map(comparisonOption),
    [runs],
  );

  function resetComparison() {
    comparisonRequest.current += 1;
    setCompareResult(null);
    setCompareLoading(false);
  }

  function closeComparison() {
    resetComparison();
    setCompareOpen(false);
  }

  useRegistryChange(refresh);

  async function refresh() {
    const [tv, r, m, ev, tpls] = await Promise.all([
      fetchDatasetVersions(workspaceId, "test"),
      listRunners(workspaceId),
      listModels(workspaceId),
      listEvaluationRuns(workspaceId),
      fetchWorkspaceTemplates(workspaceId),
    ]);
    if (tpls.ok) setTemplates(tpls.data);
    if (tv.ok) {
      setTestVersions(tv.data);
      if (tv.data[0] && !datasetVersionId) setDatasetVersionId(tv.data[0].id);
    }
    if (r.ok) {
      setRunners(r.data);
      const firstRv = r.data.flatMap(item => item.versions).find(v => v.status === "published");
      if (firstRv && !runnerVersionId) setRunnerVersionId(firstRv.id);
    }
    if (m.ok) {
      setModels(m.data);
      const firstMv = m.data.flatMap(item => item.versions)[0];
      if (firstMv && !modelVersionId) setModelVersionId(firstMv.id);
    }
    if (ev.ok) {
      setRuns(ev.data);
      if (!deepLinkHandled) {
        const params = new URLSearchParams(window.location.search);
        const urlRunId = params.get("runId");
        const urlTab = params.get("tab") === "pipeline" ? "pipeline" : "outputs";
        if (urlRunId) {
          const matched = ev.data.find(item => item.id === urlRunId);
          if (matched) {
            if (urlTab === "outputs") {
              void handleOpenOutputs(matched.id, params.get("attemptId") ?? undefined);
            } else {
              setActiveRunView({ runId: matched.id, tab: "pipeline", autoTrigger: false });
            }
          }
          setDeepLinkHandled(true);
        }
      }
    } else setError(ev.error?.message ?? "Failed to load evaluations");
  }

  useEffect(() => {
    closeComparison();
    void refresh();
  }, [workspaceId]);

  const selectedRunnerVer = useMemo(
    () => runners.flatMap(r => r.versions).find(v => v.id === runnerVersionId) ?? null,
    [runners, runnerVersionId],
  );

  const boundModelForRunner = useMemo(
    () => (selectedRunnerVer?.bound_model_id ? models.find(m => m.id === selectedRunnerVer.bound_model_id) ?? null : null),
    [selectedRunnerVer, models],
  );

  const eligibleModelsForRunner = useMemo(
    () => (boundModelForRunner ? [boundModelForRunner] : models),
    [boundModelForRunner, models],
  );

  useEffect(() => {
    const validIds = new Set(eligibleModelsForRunner.flatMap(m => m.versions.map(v => v.id)));
    if (modelVersionId && !validIds.has(modelVersionId)) {
      const first = eligibleModelsForRunner.flatMap(m => m.versions)[0];
      setModelVersionId(first?.id ?? "");
    } else if (!modelVersionId && eligibleModelsForRunner.length > 0) {
      const first = eligibleModelsForRunner.flatMap(m => m.versions)[0];
      if (first) setModelVersionId(first.id);
    }
  }, [eligibleModelsForRunner, modelVersionId]);

  const declaredSchemaProps = useMemo(() => {
    const props = (selectedRunnerVer?.input_schema?.properties ?? {}) as Record<
      string,
      { type?: string; enum?: string[] }
    >;
    return Object.entries(props);
  }, [selectedRunnerVer]);

  async function handleSubmitAndWatch() {
    setError(null);
    const typedInputs: Record<string, unknown> = {};
    for (const [k, def] of declaredSchemaProps) {
      const raw = runnerInputValues[k];
      if (raw === undefined || raw === "") continue;
      typedInputs[k] = def.type === "number" || def.type === "integer" ? Number(raw) : raw;
    }
    const res = await createEvaluationRun(workspaceId, {
      dataset_version_id: datasetVersionId,
      model_version_id: modelVersionId,
      runner_version_id: runnerVersionId,
      inputs: typedInputs,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create evaluation task");
      return;
    }
    setCreateOpen(false);
    await refresh();
    setReport(null);
    setActiveRunView({ runId: res.data.id, tab: "pipeline", autoTrigger: true });
  }

  async function handleOpenOutputs(runId: string, attemptId?: string) {
    setError(null);
    const request = ++outputRequest.current;
    setReport(null);
    setActiveRunView({ runId, tab: "outputs", attemptId, autoTrigger: false });
    setReportLoading(true);
    const res = await getEvaluationReport(workspaceId, runId, attemptId);
    if (request !== outputRequest.current) return;
    setReportLoading(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to load outputs");
      return;
    }
    setReport(res.data);
  }

  async function handleCompareRuns() {
    if (!compareLeftId || !compareRightId || compareLeftId === compareRightId) return;
    resetComparison();
    const request = comparisonRequest.current;
    setError(null);
    setCompareLoading(true);
    const res = await compareEvaluationRunsApi(workspaceId, compareLeftId, compareRightId);
    if (request !== comparisonRequest.current) return;
    setCompareLoading(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to compare evaluation runs");
      return;
    }
    setCompareResult(res.data);
  }

  async function handleTriggerOrRerun(run: EvaluationRunSummary) {
    setError(null);
    if (run.status === "queued") {
      setActiveRunView({ runId: run.id, tab: "pipeline", autoTrigger: true });
      return;
    }
    const res = await rerunEvaluation(workspaceId, run.id);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to rerun evaluation");
      return;
    }
    await refresh();
    setActiveRunView({ runId: run.id, tab: "pipeline", autoTrigger: true });
  }

  const runColumns: TableColumnDef<EvaluationRunSummary>[] = [
    {
      key: "dataset_version",
      header: isZh ? "绑定测试集版本" : "Dataset Version",
      render: run => {
        const snap = run.request_snapshot;
        return (
          <div>
            <div className="flex items-center gap-2">
              <span className="font-semibold text-cedar-ink">{String(snap.dataset_name ?? "Dataset")}</span>
              <Chip size="sm" variant="soft" color="accent">
                v{String(snap.dataset_version_number ?? 1)}
              </Chip>
            </div>
            <div className="mt-0.5 font-mono text-xs text-cedar-subtle">
              {String(snap.manifest_digest ?? "").slice(0, 12)}…
            </div>
          </div>
        );
      },
    },
    {
      key: "model_runner",
      header: isZh ? "模型 & Runner" : "Model & Runner",
      render: run => {
        const snap = run.request_snapshot;
        return (
          <div>
            <div className="font-medium text-cedar-ink">
              {String(snap.model_name ?? "Model")} ·{" "}
              <span className="text-cedar-primary-hover">{String(snap.model_version_label ?? "")}</span>
            </div>
            <div className="text-xs text-cedar-muted">
              {String(snap.runner_name ?? "Runner")} v{String(snap.runner_version ?? 1)}
            </div>
          </div>
        );
      },
    },
    {
      key: "status",
      header: isZh ? "状态" : "Status",
      render: run => (
        <Chip size="sm" variant="soft" color={statusChipColor(run.status)}>
          {run.status}
        </Chip>
      ),
    },
    {
      key: "workflow",
      header: "Argo Workflow",
      render: run => (
        <div>
          <div className="font-mono text-xs text-cedar-ink">{run.latest_attempt?.argo_workflow_name ?? "—"}</div>
          <div className="text-xs text-cedar-subtle">
            Attempt #{run.latest_attempt?.attempt_number ?? 1} · {run.latest_attempt?.argo_phase ?? run.status}
          </div>
        </div>
      ),
    },
    {
      key: "actions",
      header: isZh ? "操作 (Action)" : "Actions",
      align: "right",
      render: run => {
        const isActive = !canRerun(run);
        return (
          <div className="flex items-center justify-end gap-1.5 flex-wrap">
            <Button
              size="sm"
              variant="primary"
              onPress={() =>
                setActiveRunView({ runId: run.id, tab: "pipeline", autoTrigger: run.status === "queued" })
              }
            >
              <Activity className="h-3.5 w-3.5" />
              {isZh ? "Argo 实时视图" : "Pipeline"}
            </Button>
            <Button size="sm" variant="secondary" onPress={() => void handleOpenOutputs(run.id)}>
              <BarChart3 className="h-3.5 w-3.5" />
              {isZh ? "输出结果" : "Outputs"}
            </Button>
            <a
              href={`/evaluations?runId=${encodeURIComponent(run.id)}&tab=outputs`}
              target="_blank"
              rel="noopener noreferrer"
              title={isZh ? "在新标签页打开评测详情" : "Open evaluation in new tab"}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-cedar-border bg-cedar-surface text-cedar-muted transition-colors hover:border-cedar-primary hover:text-cedar-primary"
            >
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
            <Button size="sm" variant="ghost" isDisabled={isActive && run.status !== "queued"} onPress={() => void handleTriggerOrRerun(run)}>
              {run.status === "queued" ? <Play className="h-3.5 w-3.5" /> : <RotateCcw className="h-3.5 w-3.5" />}
              {run.status === "queued" ? (isZh ? "触发" : "Run") : isZh ? "重跑" : "Rerun"}
            </Button>
            {isActive && (
              <Button
                size="sm"
                variant="danger-soft"
                onPress={() => void cancelEvaluation(workspaceId, run.id).then(refresh)}
              >
                <Square className="h-3 w-3" />
                {isZh ? "取消" : "Cancel"}
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  const predictionColumns: TableColumnDef<EvaluationPrediction>[] = [
    {
      key: "sample",
      header: isZh ? "样本标识" : "Sample Key",
      render: p => (
        <div>
          <div className="font-mono text-xs font-semibold text-cedar-ink">{p.stable_sample_key}</div>
          <div className="text-[11px] text-cedar-subtle">rev {p.accepted_revision_id.slice(0, 8)}</div>
        </div>
      ),
    },
    {
      key: "ref",
      header: isZh ? "参考标注" : "Reference",
      render: p => <StructuredFields data={p.reference_payload} />,
    },
    {
      key: "pred",
      header: isZh ? "模型预测" : "Prediction",
      render: p => <StructuredFields data={p.prediction_payload} />,
    },
    {
      key: "metrics",
      header: isZh ? "单条指标" : "Sample Metrics",
      render: p => (
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(p.sample_metrics).map(([k, v]) => (
            <Chip key={k} size="sm" variant="soft" color="accent">
              {k}: {String(v)}
            </Chip>
          ))}
        </div>
      ),
    },
  ];

  // === Full-Page Evaluation Run Detail Workspace (Pipeline | Outputs) ===
  if (activeRunView) {
    const currentRun = runs.find(r => r.id === activeRunView.runId) ?? null;
    const snap = currentRun?.request_snapshot ?? {};
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                setActiveRunView(null);
                setReport(null);
              }}
            >
              <ArrowLeft className="h-4 w-4" />
              {isZh ? "返回评估列表" : "Back to Evaluations"}
            </Button>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-cedar-ink">
                  {String(snap.dataset_name ?? "Evaluation Run")} v{String(snap.dataset_version_number ?? 1)}
                </h1>
                {currentRun && (
                  <Chip size="sm" variant="soft" color={statusChipColor(currentRun.status)}>
                    {currentRun.status}
                  </Chip>
                )}
              </div>
              <p className="text-xs text-cedar-muted">
                {String(snap.model_name ?? "")} ({String(snap.model_version_label ?? "")}) ·{" "}
                {String(snap.runner_name ?? "")} v{String(snap.runner_version ?? 1)}
              </p>
            </div>
          </div>

          {currentRun && (
            <div className="flex flex-wrap items-center gap-2">
              {currentRun.dataset_version_id && (
                <a
                  href={`/datasets?versionId=${encodeURIComponent(currentRun.dataset_version_id)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 rounded-lg border border-cedar-border bg-cedar-surface px-2.5 py-1.5 text-xs font-semibold text-cedar-ink transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  {isZh ? "查看测试集" : "Dataset"}
                </a>
              )}
              {currentRun.runner_version_id && (
                <a
                  href={`/runners?runnerVersionId=${encodeURIComponent(currentRun.runner_version_id)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 rounded-lg border border-cedar-border bg-cedar-surface px-2.5 py-1.5 text-xs font-semibold text-cedar-ink transition-colors hover:border-cedar-primary hover:text-cedar-primary"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  {isZh ? "查看 Runner" : "Runner"}
                </a>
              )}
              <a
                href={`/evaluations?runId=${encodeURIComponent(currentRun.id)}&tab=${activeRunView.tab}${activeRunView.tab === "outputs" && activeRunView.attemptId ? "&attemptId=" + encodeURIComponent(activeRunView.attemptId) : ""}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg border border-cedar-border bg-cedar-surface px-2.5 py-1.5 text-xs font-semibold text-cedar-ink transition-colors hover:border-cedar-primary hover:text-cedar-primary"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {isZh ? "新标签页打开" : "New Tab"}
              </a>
              <Button size="sm" variant="secondary" isDisabled={!canRerun(currentRun)} onPress={() => void handleTriggerOrRerun(currentRun)}>
                <RotateCcw className="h-3.5 w-3.5" />
                {isZh ? "重跑整条评估" : "Rerun"}
              </Button>
            </div>
          )}
        </div>

        {/* Full-Page Top Tab Switcher: Pipeline | Outputs */}
        <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-cedar-border bg-cedar-surface p-1.5">
          <button
            type="button"
            onClick={() => setActiveRunView(prev => (prev ? { ...prev, tab: "pipeline", autoTrigger: false } : null))}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
              activeRunView.tab === "pipeline"
                ? "bg-cedar-primary text-white shadow-xs"
                : "text-cedar-muted hover:bg-cedar-surface-muted hover:text-cedar-ink"
            }`}
          >
            <Activity className="h-4 w-4" />
            <span>{isZh ? "Pipeline (DAG / 日志 / YAML / Retry)" : "Pipeline (DAG / Logs / YAML / Retry)"}</span>
          </button>
          <button
            type="button"
            onClick={() => void handleOpenOutputs(activeRunView.runId, activeRunView.attemptId)}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
              activeRunView.tab === "outputs"
                ? "bg-cedar-primary text-white shadow-xs"
                : "text-cedar-muted hover:bg-cedar-surface-muted hover:text-cedar-ink"
            }`}
          >
            <BarChart3 className="h-4 w-4" />
            <span>{isZh ? "Outputs (指标汇总 & 逐条预测)" : "Outputs (Metrics & Predictions)"}</span>
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}

        {activeRunView.tab === "pipeline" ? (
          <ArgoPipelinePanel
            workspaceId={workspaceId}
            runId={activeRunView.runId}
            autoTrigger={activeRunView.autoTrigger}
            locale={locale}
            onComplete={() => void refresh()}
            onOpenOutputs={id => void handleOpenOutputs(id)}
            onClose={() => setActiveRunView(null)}
          />
        ) : (
          <div id={report?"nav-target-"+report.attempt.id:undefined} className="space-y-5">
            {reportLoading ? (
              <div className="rounded-2xl border border-cedar-border bg-cedar-surface py-12 text-center text-sm text-cedar-muted">
                {isZh ? "正在加载评估指标与逐条预测结果..." : "Loading evaluation metrics & predictions..."}
              </div>
            ) : report ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-cedar-surface px-5 py-3.5">
                  <div className="flex flex-wrap items-center gap-3 text-xs text-cedar-muted">
                    {report.run.attempts.length > 1 ? (
                      <CedarSelect
                        size="sm"
                        className="min-w-[160px]"
                        value={report.attempt.id}
                        onChange={attId => void handleOpenOutputs(report.run.id, attId)}
                        options={report.run.attempts.map(att => ({
                          value: att.id,
                          label: `Attempt #${att.attempt_number} (${att.status})`,
                        }))}
                      />
                    ) : (
                      <span>Attempt #{report.attempt.attempt_number}</span>
                    )}
                    <span>
                      · {report.predictions.length} {isZh ? "条样本预测结果" : "sample predictions"}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <a
                      href={`/api/workspaces/${workspaceId}/evaluations/${report.run.id}/report/export?locale=en&format=markdown&attempt_id=${report.attempt.id}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Button size="sm" variant="secondary">
                        <Download className="h-3.5 w-3.5" />
                        {isZh ? "导出英文 (.md)" : "Export EN (.md)"}
                      </Button>
                    </a>
                    <a
                      href={`/api/workspaces/${workspaceId}/evaluations/${report.run.id}/report/export?locale=zh-CN&format=markdown&attempt_id=${report.attempt.id}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Button size="sm" variant="secondary">
                        <Download className="h-3.5 w-3.5" />
                        {isZh ? "导出中文 (.md)" : "Export ZH (.md)"}
                      </Button>
                    </a>
                    <a
                      href={`/api/workspaces/${workspaceId}/evaluations/${report.run.id}/report/export?locale=${locale}&format=json&attempt_id=${report.attempt.id}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Button size="sm" variant="secondary">
                        <Download className="h-3.5 w-3.5" />
                        {isZh ? "导出 JSON" : "Export JSON"}
                      </Button>
                    </a>
                    {report.metrics_download_url && (
                      <a href={report.metrics_download_url} target="_blank" rel="noreferrer">
                        <Button size="sm" variant="ghost">
                          metrics.json
                        </Button>
                      </a>
                    )}
                    {report.predictions_download_url && (
                      <a href={report.predictions_download_url} target="_blank" rel="noreferrer">
                        <Button size="sm" variant="ghost">
                          predictions.jsonl
                        </Button>
                      </a>
                    )}
                  </div>
                </div>

                {report.attempt.alerts.length > 0 && (
                  <div className="rounded-xl border border-red-200 bg-red-50 p-4 space-y-1.5">
                    {report.attempt.alerts.map((al, idx) => (
                      <div key={`${al.code}-${idx}`} className="text-xs text-red-700">
                        <strong>{ALERT_LABELS[locale][al.code] ?? al.code}</strong>
                        {al.sample_key ? ` (${al.sample_key})` : ""}: {al.message}
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {report.metrics.map(m => (
                    <div key={m.metric_key} className="rounded-2xl border border-cedar-border bg-cedar-surface p-4">
                      <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">{m.metric_key}</div>
                      <div className="mt-1 flex items-baseline gap-1.5">
                        <span className="text-2xl font-bold text-cedar-ink tabular-nums">{m.value}</span>
                        <span className="text-xs text-cedar-muted">{m.unit}</span>
                      </div>
                      <div className="mt-1 text-[11px] text-cedar-subtle">
                        {m.valid_sample_count} {isZh ? "有效样本" : "valid samples"} · {m.calculator_version}
                      </div>
                    </div>
                  ))}
                </div>

                <PaginatedTable
                  navigatorView="outputs"
                  rows={report.predictions}
                  rowKey={p => p.source_item_id}
                  columns={predictionColumns}
                  locale={locale}
                  searchPlaceholder={isZh ? "按样本 Key 过滤..." : "Filter by sample key..."}
                  searchFilter={(p, q) => p.stable_sample_key.toLowerCase().includes(q)}
                />
              </>
            ) : (
              <div className="rounded-2xl border border-dashed border-cedar-border bg-cedar-surface py-12 text-center text-sm text-cedar-muted">
                {isZh ? "该评估任务尚未产出报告，请先在 Pipeline 页查看执行状态。" : "No evaluation report yet. Check the Pipeline tab for live status."}
              </div>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "Argo 模型评估与实时流水线" : "Argo Model Evaluations"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "最小绑定维度为冻结测试集版本（如 v1）；点击 Action 列按钮通过 WebSocket 实时查看 Argo DAG 或下钻输出结果。"
              : "Bound to frozen test dataset versions (e.g. v1); stream live Argo DAGs via WebSocket or inspect structured outputs."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {compareOptions.length >= 2 && (
            <Button
              variant="secondary"
              size="sm"
              onPress={() => {
                setCompareLeftId(compareOptions[0].value);
                setCompareRightId(compareOptions[1].value);
                resetComparison();
                setCompareOpen(true);
              }}
            >
              <BarChart3 className="h-4 w-4" />
              {isZh ? "对比评估" : "Compare Runs"}
            </Button>
          )}
          <Button variant="primary" size="sm" onPress={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            {isZh ? "发起评估任务" : "New Evaluation"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <Tabs defaultSelectedKey="runs" className="w-full">
        <Tabs.ListContainer>
          <Tabs.List aria-label="Evaluations Sections">
            <Tabs.Tab id="runs">
              <Activity className="mr-1.5 h-3.5 w-3.5" />
              {isZh ? `评估任务 (${runs.length})` : `Runs (${runs.length})`}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="runners">
              <Cpu className="mr-1.5 h-3.5 w-3.5" />
              {isZh ? `Argo Runners 配置 (${runners.length})` : `Runners (${runners.length})`}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="models">
              <Box className="mr-1.5 h-3.5 w-3.5" />
              {isZh ? `待评测模型 (${models.length})` : `Models (${models.length})`}
              <Tabs.Indicator />
            </Tabs.Tab>
          </Tabs.List>
        </Tabs.ListContainer>

        <Tabs.Panel id="runs" className="space-y-4 pt-4">
          <PaginatedTable
            navigatorView="runs"
            navigatorAttempt={run => run.latest_attempt?.id ?? null}
            rows={runs}
            rowKey={r => r.id}
            columns={runColumns}
            locale={locale}
            searchPlaceholder={isZh ? "按数据集、模型或 Workflow 搜索..." : "Search dataset, model, or workflow..."}
            searchFilter={(r, q) => {
              const s = r.request_snapshot;
              return (
                String(s.dataset_name ?? "").toLowerCase().includes(q) ||
                String(s.model_name ?? "").toLowerCase().includes(q) ||
                String(r.latest_attempt?.argo_workflow_name ?? "").toLowerCase().includes(q)
              );
            }}
            emptyTitle={isZh ? "暂无评估任务" : "No evaluation runs yet"}
            emptyDescription={isZh ? "点击右上角「发起评估任务」绑定冻结测试集版本运行 Argo 评估。" : "Click 'New Evaluation' to run an Argo benchmark on a frozen test dataset version."}
          />
        </Tabs.Panel>

        <Tabs.Panel id="runners" className="pt-4">
          <RunnersRegistryTab
            workspaceId={workspaceId}
            locale={locale}
            runners={runners}
            templates={templates}
            onChanged={refresh}
          />
        </Tabs.Panel>

        <Tabs.Panel id="models" className="pt-4">
          <ModelsRegistryTab
            workspaceId={workspaceId}
            locale={locale}
            models={models}
            onChanged={refresh}
          />
        </Tabs.Panel>
      </Tabs>

      {/* Compare Two Evaluation Runs Modal */}
      <ModalDialog
        open={compareOpen}
        title={isZh ? "评估结果并排对比" : "Compare Evaluation Runs"}
        subtitle={
          isZh
            ? "选择两次成功的评估。仅在基线和有效样本数一致时展示指标变化。"
            : "Select two successful runs. Deltas require matching baselines and valid sample counts."
        }
        maxWidthClass="max-w-3xl"
        onClose={closeComparison}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={closeComparison}>
              {isZh ? "关闭" : "Close"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!compareLeftId || !compareRightId || compareLeftId === compareRightId || compareLoading}
              onPress={() => void handleCompareRuns()}
            >
              {compareLoading ? (isZh ? "对比中..." : "Comparing...") : isZh ? "开始对比" : "Compare"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "基准运行 (Left)" : "Baseline Run (Left)"}</label>
              <CedarSelect
                size="sm"
                className="w-full"
                wrapLabels
                value={compareLeftId}
                ariaLabel={isZh ? "基准运行" : "Baseline run"}
                onChange={id => { resetComparison(); setCompareLeftId(id); }}
                options={compareOptions}
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">{isZh ? "对比运行 (Right)" : "Candidate Run (Right)"}</label>
              <CedarSelect
                size="sm"
                className="w-full"
                wrapLabels
                value={compareRightId}
                ariaLabel={isZh ? "对比运行" : "Candidate run"}
                onChange={id => { resetComparison(); setCompareRightId(id); }}
                options={compareOptions}
              />
            </div>
          </div>

          {compareResult && (
            <div className="space-y-3">
              <div
                className={`rounded-xl border px-3.5 py-2.5 text-xs ${
                  compareResult.comparable
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                {compareResult.comparable
                  ? isZh
                    ? "两次评估使用相同的冻结测试集与 Runner 基线，指标可直接对比。"
                    : "Both runs share the exact same frozen test dataset and runner baseline."
                  : isZh
                    ? `无法直接比较：${compareResult.differences.join("；")}`
                    : `Not comparable: ${compareResult.differences.join("; ")}`}
              </div>

              <div className="overflow-x-auto rounded-xl border border-cedar-separator">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-cedar-separator bg-cedar-bg text-cedar-muted">
                      <th className="px-3 py-2 font-semibold">{isZh ? "指标" : "Metric"}</th>
                      <th className="px-3 py-2 font-semibold text-right">Left</th>
                      <th className="px-3 py-2 font-semibold text-right">Right</th>
                      <th className="px-3 py-2 font-semibold text-right">Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Array.from(
                      new Set([
                        ...compareResult.left.metrics.map(m => m.metric_key),
                        ...compareResult.right.metrics.map(m => m.metric_key),
                      ]),
                    ).map(metricName => {
                      const lm = compareResult.left.metrics.find(m => m.metric_key === metricName);
                      const rm = compareResult.right.metrics.find(m => m.metric_key === metricName);
                      const delta = compareResult.comparable && lm && rm ? rm.value - lm.value : null;
                      return (
                        <tr key={metricName} className="border-b border-cedar-separator last:border-b-0">
                          <td className="px-3 py-2 font-semibold text-cedar-ink">{metricName}</td>
                          <td className="px-3 py-2 text-right font-mono">{lm ? `${lm.value} ${lm.unit ?? ""}` : "—"}</td>
                          <td className="px-3 py-2 text-right font-mono">{rm ? `${rm.value} ${rm.unit ?? ""}` : "—"}</td>
                          <td className="px-3 py-2 text-right font-mono text-cedar-primary">
                            {delta !== null ? `${delta >= 0 ? "+" : ""}${delta.toFixed(4)}` : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <SampleComparison key={compareResult.left.run.id + compareResult.right.run.id}
                result={compareResult} workspaceId={workspaceId} locale={locale} />
            </div>
          )}
        </div>
      </ModalDialog>

      {/* New Evaluation Modal (Dynamic Runner Schema Inputs — Zero JSON!) */}
      <ModalDialog
        open={createOpen}
        title={isZh ? "发起 Argo 评估任务" : "Launch Argo Evaluation Task"}
        subtitle={isZh ? "仅允许绑定已发布的 test 冻结版本（如 v1），确保指标可复现。" : "Only published frozen test dataset versions (e.g. v1) are eligible."}
        onClose={() => setCreateOpen(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setCreateOpen(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!datasetVersionId || !runnerVersionId || !modelVersionId}
              onPress={() => void handleSubmitAndWatch()}
            >
              <Play className="h-3.5 w-3.5" />
              {isZh ? "发起并打开实时 Pipeline" : "Launch & Watch Live"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh ? "冻结测试集版本（最小绑定维度）" : "Frozen Test Dataset Version"}
            </label>
            <CedarSelect
              className="w-full"
              value={datasetVersionId}
              onChange={setDatasetVersionId}
              placeholder={isZh ? "请选择测试集版本..." : "Select test version..."}
              options={testVersions.map(v => ({
                value: v.id,
                label: `${v.dataset_name} · ${v.version_label} (${v.member_count} samples)`,
              }))}
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">Argo Runner</label>
            <CedarSelect
              className="w-full"
              value={runnerVersionId}
              onChange={val => {
                setRunnerVersionId(val);
                setRunnerInputValues({});
              }}
              placeholder={isZh ? "选择已发布 Runner..." : "Select published runner..."}
              options={runners.flatMap(r =>
                r.versions
                  .filter(v => v.status === "published")
                  .map(v => {
                    const bm = v.bound_model_id ? models.find(m => m.id === v.bound_model_id) : null;
                    return {
                      value: v.id,
                      label: `${r.name} v${v.version}${bm ? ` · [${bm.name}]` : ""} (${v.workflow_template_name})`,
                    };
                  }),
              )}
            />
          </div>

          <div className="space-y-1">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-cedar-muted">
                {isZh ? "待评估模型版本" : "Model Version"}
              </label>
              {boundModelForRunner && (
                <Chip size="sm" variant="soft" color="accent">
                  {isZh
                    ? `Runner 已绑定模型：${boundModelForRunner.name}`
                    : `Bound to model: ${boundModelForRunner.name}`}
                </Chip>
              )}
            </div>
            <CedarSelect
              className="w-full"
              value={modelVersionId}
              onChange={setModelVersionId}
              placeholder={isZh ? "选择模型版本..." : "Select model version..."}
              options={eligibleModelsForRunner.flatMap(m =>
                m.versions.map(v => ({
                  value: v.id,
                  label: `${m.name} · ${v.version_label}`,
                })),
              )}
            />
          </div>

          {declaredSchemaProps.length > 0 && (
            <div className="space-y-3 rounded-xl border border-cedar-separator bg-cedar-bg p-4">
              <div className="text-xs font-semibold text-cedar-muted">
                {isZh ? "Runner 业务参数" : "Runner Parameters"}
              </div>
              {declaredSchemaProps.map(([key, def]) => (
                <div key={key} className="space-y-1">
                  <label className="text-xs font-medium text-cedar-ink">{key}</label>
                  {def.enum ? (
                    <CedarSelect
                      className="w-full"
                      value={runnerInputValues[key] ?? def.enum[0] ?? ""}
                      onChange={val => setRunnerInputValues(prev => ({ ...prev, [key]: val }))}
                      options={def.enum.map(opt => ({ value: opt, label: opt }))}
                    />
                  ) : (
                    <Input
                      type={def.type === "number" || def.type === "integer" ? "number" : "text"}
                      value={runnerInputValues[key] ?? ""}
                      onChange={e => setRunnerInputValues(prev => ({ ...prev, [key]: e.target.value }))}
                      className="w-full"
                    />
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </ModalDialog>
    </div>
  );
}
