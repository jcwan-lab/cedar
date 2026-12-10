import { useEffect, useState } from "react";
import { fetchDatasetVersions } from "../../core/api/datasets";
import {
  cancelEvaluation,
  createEvaluationRun,
  getEvaluationReport,
  listEvaluationRuns,
  listModels,
  listRunners,
  rerunEvaluation,
} from "../../core/api/evaluation";
import type { Locale } from "../../core/enums";
import type { DatasetVersionListItem } from "../../core/types/datasets";
import type {
  EvaluationReport,
  EvaluationRunSummary,
  ModelSummary,
  RunnerSummary,
} from "../../core/types/evaluation";
import { ArgoPipelinePanel } from "./ArgoPipelinePanel";

interface EvaluationsViewProps {
  workspaceId: string;
  locale: Locale;
  onBack: () => void;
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

export function EvaluationsView({ workspaceId, locale, onBack }: EvaluationsViewProps) {
  const [testVersions, setTestVersions] = useState<DatasetVersionListItem[]>([]);
  const [runners, setRunners] = useState<RunnerSummary[]>([]);
  const [models, setModels] = useState<ModelSummary[]>([]);
  const [runs, setRuns] = useState<EvaluationRunSummary[]>([]);
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [liveRun, setLiveRun] = useState<{ runId: string; autoTrigger: boolean } | null>(null);
  const [datasetVersionId, setDatasetVersionId] = useState("");
  const [modelVersionId, setModelVersionId] = useState("");
  const [runnerVersionId, setRunnerVersionId] = useState("");
  const [inputsJson, setInputsJson] = useState("{}");
  const [error, setError] = useState<string | null>(null);

  const isZh = locale === "zh-CN";

  async function refresh() {
    const [tv, r, m, ev] = await Promise.all([
      fetchDatasetVersions(workspaceId, "test"),
      listRunners(workspaceId),
      listModels(workspaceId),
      listEvaluationRuns(workspaceId),
    ]);
    if (tv.ok) {
      setTestVersions(tv.data);
      if (tv.data[0] && !datasetVersionId) setDatasetVersionId(tv.data[0].id);
    }
    if (r.ok) {
      setRunners(r.data);
      const firstRunnerVer = r.data.flatMap(item => item.versions).find(v => v.status === "published");
      if (firstRunnerVer && !runnerVersionId) setRunnerVersionId(firstRunnerVer.id);
    }
    if (m.ok) {
      setModels(m.data);
      const firstModelVer = m.data.flatMap(item => item.versions)[0];
      if (firstModelVer && !modelVersionId) setModelVersionId(firstModelVer.id);
    }
    if (ev.ok) {
      setRuns(ev.data);
    } else {
      setError(ev.error?.message ?? "Failed to load evaluations");
    }
  }

  useEffect(() => {
    void refresh();
  }, [workspaceId]);

  async function handleSubmitAndWatch() {
    setError(null);
    try {
      const parsedInputs = JSON.parse(inputsJson) as Record<string, unknown>;
      const res = await createEvaluationRun(workspaceId, {
        dataset_version_id: datasetVersionId.trim(),
        model_version_id: modelVersionId,
        runner_version_id: runnerVersionId,
        inputs: parsedInputs,
      });
      if (!res.ok) {
        setError(res.error?.message ?? "Failed to create evaluation run");
        return;
      }
      await refresh();
      setReport(null);
      setLiveRun({ runId: res.data.id, autoTrigger: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleOpenOutputs(runId: string) {
    setError(null);
    const res = await getEvaluationReport(workspaceId, runId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to load evaluation outputs");
      return;
    }
    setReport(res.data);
  }

  async function handleTriggerOrRerun(run: EvaluationRunSummary) {
    setError(null);
    if (run.status === "queued") {
      setLiveRun({ runId: run.id, autoTrigger: true });
      return;
    }
    const res = await rerunEvaluation(workspaceId, run.id);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to rerun evaluation");
      return;
    }
    await refresh();
    setLiveRun({ runId: run.id, autoTrigger: true });
  }

  return (
    <section className="workspace-shell">
      <div className="workspace-bar">
        <div>
          <h2>{isZh ? "Argo 原生评估任务与实时流水线" : "Argo Native Evaluations & Live Pipelines"}</h2>
          <p className="muted">
            {isZh
              ? "最小绑定维度为冻结测试集版本（如 v1）；点击 Action 按钮可基于 WebSocket 实时查看 Argo DAG 并查询输出结果。"
              : "Bound to immutable test dataset versions (e.g. v1); use Action buttons to stream live Argo DAGs via WebSocket or inspect outputs."}
          </p>
        </div>
        <button type="button" className="ghost-button" onClick={onBack}>
          {isZh ? "返回模块列表" : "Back to modules"}
        </button>
      </div>

      {error && <p className="error-banner">{error}</p>}

      <div className="module-panel">
        <h3>{isZh ? "新建评估任务（绑定冻结数据集版本）" : "Create Evaluation Task (Frozen Dataset Version)"}</h3>
        <div className="field-grid">
          <select value={datasetVersionId} onChange={e => setDatasetVersionId(e.target.value)}>
            <option value="">
              {isZh ? "选择冻结测试集版本（如 v1）" : "Select frozen test DatasetVersion (e.g. v1)"}
            </option>
            {testVersions.map(v => (
              <option key={v.id} value={v.id}>
                {v.dataset_name} · {v.version_label} ({v.member_count} samples · {v.manifest_digest.slice(0, 8)})
              </option>
            ))}
          </select>
          <select value={runnerVersionId} onChange={e => setRunnerVersionId(e.target.value)}>
            <option value="">{isZh ? "选择已发布 Runner 版本" : "Select published RunnerVersion"}</option>
            {runners.flatMap(r =>
              r.versions
                .filter(v => v.status === "published")
                .map(v => (
                  <option key={v.id} value={v.id}>
                    {r.name} v{v.version} ({v.workflow_template_name})
                  </option>
                )),
            )}
          </select>
          <select value={modelVersionId} onChange={e => setModelVersionId(e.target.value)}>
            <option value="">{isZh ? "选择模型版本" : "Select ModelVersion"}</option>
            {models.flatMap(m =>
              m.versions.map(v => (
                <option key={v.id} value={v.id}>
                  {m.name} · {v.version_label}
                </option>
              )),
            )}
          </select>
          <input value={inputsJson} onChange={e => setInputsJson(e.target.value)} placeholder='{"language":"en"}' />
          <button
            type="button"
            className="primary-button"
            disabled={!datasetVersionId || !runnerVersionId || !modelVersionId}
            onClick={() => void handleSubmitAndWatch()}
          >
            {isZh ? "发起并实时查看 Pipeline" : "Launch & Watch Live Pipeline"}
          </button>
        </div>
      </div>

      {liveRun && (
        <ArgoPipelinePanel
          workspaceId={workspaceId}
          runId={liveRun.runId}
          autoTrigger={liveRun.autoTrigger}
          locale={locale}
          onComplete={() => void refresh()}
          onOpenOutputs={id => void handleOpenOutputs(id)}
          onClose={() => setLiveRun(null)}
        />
      )}

      <div className="module-panel">
        <h3>{isZh ? "评估任务列表" : "Evaluation Tasks"}</h3>
        {runs.length === 0 ? (
          <p className="muted">{isZh ? "暂无可访问的评估任务。" : "No accessible evaluation tasks yet."}</p>
        ) : (
          <div className="table-wrap">
            <table className="cedar-table">
              <thead>
                <tr>
                  <th>{isZh ? "绑定数据版本" : "Dataset Version"}</th>
                  <th>{isZh ? "模型 / Runner" : "Model / Runner"}</th>
                  <th>{isZh ? "状态" : "Status"}</th>
                  <th>{isZh ? "Argo Workflow" : "Argo Workflow"}</th>
                  <th>{isZh ? "操作 (Action)" : "Actions"}</th>
                </tr>
              </thead>
              <tbody>
                {runs.map(run => {
                  const snap = run.request_snapshot;
                  const verNum = snap.dataset_version_number ?? "?";
                  const isActive = ["queued", "submitted", "running", "collecting", "cancelling"].includes(run.status);
                  return (
                    <tr key={run.id}>
                      <td>
                        <strong>
                          {String(snap.dataset_name ?? "Dataset")} · v{String(verNum)}
                        </strong>
                        <div className="muted">
                          <code>{String(snap.manifest_digest ?? "").slice(0, 12)}</code>
                        </div>
                      </td>
                      <td>
                        <div>
                          {String(snap.model_name ?? "Model")} ({String(snap.model_version_label ?? "")})
                        </div>
                        <div className="muted">
                          {String(snap.runner_name ?? "Runner")} v{String(snap.runner_version ?? 1)}
                        </div>
                      </td>
                      <td>
                        <span className={`badge ${run.status === "succeeded" ? "primary" : "accent"}`}>
                          {run.status}
                        </span>
                      </td>
                      <td>
                        <code>{run.latest_attempt?.argo_workflow_name ?? "-"}</code>
                        <div className="muted">
                          Attempt #{run.latest_attempt?.attempt_number ?? 1} ·{" "}
                          {run.latest_attempt?.argo_phase ?? run.status}
                        </div>
                      </td>
                      <td>
                        <div className="row-actions">
                          <button
                            type="button"
                            className="primary-button"
                            onClick={() => setLiveRun({ runId: run.id, autoTrigger: run.status === "queued" })}
                          >
                            {isZh ? "Argo 实时视图" : "Argo Pipeline"}
                          </button>
                          <button
                            type="button"
                            className="ghost-button"
                            onClick={() => void handleOpenOutputs(run.id)}
                          >
                            {isZh ? "输出结果" : "Outputs"}
                          </button>
                          <button
                            type="button"
                            className="ghost-button"
                            onClick={() => void handleTriggerOrRerun(run)}
                          >
                            {run.status === "queued"
                              ? isZh
                                ? "触发运行"
                                : "Trigger"
                              : isZh
                                ? "重跑"
                                : "Rerun"}
                          </button>
                          {isActive && (
                            <button
                              type="button"
                              className="ghost-button"
                              onClick={() => void cancelEvaluation(workspaceId, run.id).then(() => refresh())}
                            >
                              {isZh ? "取消" : "Cancel"}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {report && (
        <div className="module-panel">
          <div className="row-between">
            <div>
              <h3>
                {isZh ? "评估输出结果" : "Evaluation Outputs"} ·{" "}
                {String(report.run.request_snapshot.dataset_name ?? "Dataset")} v
                {String(report.run.request_snapshot.dataset_version_number ?? "?")} · Attempt #
                {report.attempt.attempt_number} ({report.attempt.status})
              </h3>
            </div>
            <div className="row-actions">
              {report.metrics_download_url && (
                <a className="ghost-button" href={report.metrics_download_url} target="_blank" rel="noreferrer">
                  metrics.json
                </a>
              )}
              {report.predictions_download_url && (
                <a className="ghost-button" href={report.predictions_download_url} target="_blank" rel="noreferrer">
                  predictions.jsonl
                </a>
              )}
              <button type="button" className="ghost-button" onClick={() => setReport(null)}>
                {isZh ? "收起" : "Close"}
              </button>
            </div>
          </div>

          {report.attempt.alerts.length > 0 && (
            <div className="error-banner">
              {report.attempt.alerts.map((al, idx) => (
                <div key={`${al.code}-${idx}`}>
                  <strong>{ALERT_LABELS[locale][al.code] ?? al.code}</strong>
                  {al.sample_key ? ` (${al.sample_key})` : ""}: {al.message}
                </div>
              ))}
            </div>
          )}

          <div className="module-grid">
            {report.metrics.map(m => (
              <div key={m.metric_key} className="module-card">
                <strong>{m.metric_key}</strong>
                <div>
                  {m.value} {m.unit} ({m.valid_sample_count} samples)
                </div>
                <code className="muted">{m.calculator_version}</code>
              </div>
            ))}
          </div>

          {report.predictions.length > 0 && (
            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="cedar-table">
                <thead>
                  <tr>
                    <th>Sample Key</th>
                    <th>Revision</th>
                    <th>{isZh ? "参考标注" : "Reference"}</th>
                    <th>{isZh ? "模型预测" : "Prediction"}</th>
                    <th>{isZh ? "单条指标" : "Metrics"}</th>
                  </tr>
                </thead>
                <tbody>
                  {report.predictions.map(p => (
                    <tr key={p.stable_sample_key}>
                      <td>
                        <code>{p.stable_sample_key}</code>
                      </td>
                      <td>
                        <code>{p.accepted_revision_id.slice(0, 8)}</code>
                      </td>
                      <td>
                        <code>{JSON.stringify(p.reference_payload)}</code>
                      </td>
                      <td>
                        <code>{JSON.stringify(p.prediction_payload)}</code>
                      </td>
                      <td>
                        <code>{JSON.stringify(p.sample_metrics)}</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
