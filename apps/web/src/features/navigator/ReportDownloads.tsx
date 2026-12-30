import { saveArtifact } from "../../core/api/download";
import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { getEvaluationReport, listEvaluationRuns } from "../../core/api/evaluation";
import type { EvaluationRunSummary } from "../../core/types/evaluation";
import { unwrap } from "./exports";

interface Props {
  workspace: string;
  task?: string;
  attempt?: string | null;
  zh: boolean;
  pinned?: boolean;
}

export function ReportDownloads({ workspace, task, attempt, zh, pinned }: Props) {
  const [open, setOpen] = useState(!pinned);
  const [runs, setRuns] = useState<EvaluationRunSummary[]>([]);
  const [run, setRun] = useState(task ?? "");
  const [execution, setExecution] = useState(attempt ?? "");
  const [format, setFormat] = useState("markdown");
  const [language, setLanguage] = useState(zh ? "zh-CN" : "en");
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  const label = zh ? "下载评估报告" : "Download evaluation report";
  useEffect(() => {
    if (!open || pinned) return;
    let disposed = false;
    listEvaluationRuns(workspace)
      .then(unwrap)
      .then((rows) => {
        if (disposed) return;
        setRuns(rows);
        if (!attempt) setExecution(rows.find((r) => r.id === task)?.latest_attempt?.id ?? "");
      })
      .catch(() => {
        if (!disposed) setError(true);
      });
    return () => {
      disposed = true;
    };
  }, [open, pinned, workspace, task, attempt]);
  if (!open)
    return (
      <button type="button" className="nav-link" onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  const selected = runs.find((r) => r.id === run);
  const report = format === "markdown" || format === "json";
  const available = pinned || selected?.attempts.some((a) => a.id === execution);
  async function download() {
    if (busy || !available || !run || !execution) return;
    setBusy(true);
    setError(false);
    try {
      if (report) {
        const query = new URLSearchParams({ locale: language, format, attempt_id: execution });
        const response = await fetch(`/api/workspaces/${workspace}/evaluations/${run}/report/export?${query}`, {
          redirect: "error",
        });
        const expected = format === "markdown" ? "text/markdown" : "application/json";
        if (!response.ok || response.headers.get("content-type")?.split(";")[0] !== expected) throw new Error();
        const a = document.createElement("a");
        a.href = URL.createObjectURL(await response.blob());
        a.download = `cedar-eval-${run}-${execution}-${language}.${format === "markdown" ? "md" : "json"}`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      } else {
        const data = unwrap(await getEvaluationReport(workspace, run, execution));
        const url = format === "metrics" ? data.metrics_download_url : data.predictions_download_url;
        if (data.run.id !== run || data.attempt.id !== execution || !url) throw new Error();
        saveArtifact(url, format === "metrics" ? "metrics.json" : "predictions.jsonl");
      }
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="nav-card nav-export" aria-label={label}>
      <header>{label}</header>
      <fieldset disabled={busy}>
        {!pinned && (
          <div className="export-pair">
            <label>
              {zh ? "评估任务" : "Evaluation"}
              <select
                value={run}
                onChange={(e) => {
                  setRun(e.target.value);
                  setExecution(runs.find((r) => r.id === e.target.value)?.latest_attempt?.id ?? "");
                }}
              >
                <option value="">{zh ? "选择任务" : "Select task"}</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.display_id} · {String(r.request_snapshot.model_name ?? r.status)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {zh ? "执行" : "Attempt"}
              <select value={execution} onChange={(e) => setExecution(e.target.value)}>
                <option value="">{zh ? "选择执行" : "Select attempt"}</option>
                {selected?.attempts.map((a) => (
                  <option value={a.id} key={a.id}>
                    {a.attempt_number} · {a.status}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
        <div className="export-pair">
          <label>
            {zh ? "文件" : "File"}
            <select
              value={format}
              onChange={(e) => {
                setFormat(e.target.value);
                setError(false);
              }}
            >
              <option value="markdown">Markdown</option>
              <option value="json">JSON</option>
              <option value="metrics">{zh ? "指标" : "Metrics"}</option>
              <option value="predictions">{zh ? "预测结果" : "Predictions"}</option>
            </select>
          </label>
          {report && (
            <label>
              {zh ? "报告语言" : "Report language"}
              <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="zh-CN">中文</option>
                <option value="en">English</option>
              </select>
            </label>
          )}
        </div>
        <button
          className="export-primary"
          type="button"
          disabled={!execution || !available}
          onClick={() => void download()}
        >
          <Download size={15} />
          {zh ? "下载" : "Download"}
        </button>
      </fieldset>
      {error && (
        <div role="alert">
          {zh ? "文件不可用，请检查执行状态和权限。" : "File unavailable. Check the attempt and access."}
        </div>
      )}
    </section>
  );
}
