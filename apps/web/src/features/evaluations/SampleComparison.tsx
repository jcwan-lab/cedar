import { useEffect, useMemo, useState } from "react";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { fetchDatasetItem } from "../../core/api/datasets";
import type { Locale } from "../../core/enums";
import type { EvaluationCompareResult, EvaluationPrediction } from "../../core/types/evaluation";

type Change = "improved" | "regressed" | "missing" | "unchanged" | "unscored";

function compareScore(left: EvaluationPrediction | undefined, right: EvaluationPrediction | undefined,
  key: string, higher: boolean): Change {
  if (!left || !right || left.is_empty_prediction || right.is_empty_prediction) return "missing";
  const a = left.sample_metrics[key], b = right.sample_metrics[key];
  if (typeof a !== "number" || typeof b !== "number") return "unscored";
  if (a === b) return "unchanged";
  return (b > a) === higher ? "improved" : "regressed";
}

function InputPreview({ workspaceId, datasetId, versionId, itemId, locale }: {
  workspaceId: string; datasetId: string; versionId: string; itemId: string; locale: Locale;
}) {
  const [input, setInput] = useState<Record<string, unknown> | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setInput(null);
    setFailed(false);
    void fetchDatasetItem(workspaceId, datasetId, itemId, versionId).then(res => {
      if (!active) return;
      if (res.ok) setInput(res.data.input_payload);
      else setFailed(true);
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [workspaceId, datasetId, versionId, itemId]);
  if (failed) return <p role="status">{locale === "zh-CN" ? "无法读取样本输入" : "Sample input unavailable"}</p>;
  return input ? <StructuredFields data={input} locale={locale} /> : <span>…</span>;
}

export function SampleComparison({ result, workspaceId, locale }: {
  result: EvaluationCompareResult; workspaceId: string; locale: Locale;
}) {
  const zh = locale === "zh-CN";
  const { left, right } = result;
  const metrics = left.metrics.filter(m => right.metrics.some(r => r.metric_key === m.metric_key &&
    r.direction === m.direction && r.unit === m.unit && r.calculator_version === m.calculator_version));
  const [metric, setMetric] = useState(metrics[0]?.metric_key ?? "");
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState("");
  const labels = { all: zh ? "全部" : "All", regressed: zh ? "退步" : "Regressed", improved: zh ? "改善" : "Improved",
    missing: zh ? "预测缺失" : "Missing prediction", unchanged: zh ? "持平" : "Unchanged", unscored: zh ? "无法评分" : "Unscored" };
  const higher = metrics.find(m => m.metric_key === metric)?.direction === "higher_is_better";
  const rows = useMemo(() => {
    const a = new Map(left.predictions.map(p => [p.stable_sample_key, p]));
    const b = new Map(right.predictions.map(p => [p.stable_sample_key, p]));
    return [...new Set([...a.keys(), ...b.keys()])].sort().map(key => ({
      key, a: a.get(key), b: b.get(key), change: result.comparable ? compareScore(a.get(key), b.get(key), metric, higher) : "unscored" as const,
    })).filter(row => filter === "all" || row.change === filter);
  }, [left.predictions, right.predictions, metric, higher, filter, result.comparable]);
  const current = rows.find(r => r.key === selected);
  return <section className="space-y-3">
    {result.changed_inputs.map(k => <p key={k}><strong>{k}</strong> {JSON.stringify(left.run.inputs[k]) ?? "—"} → {JSON.stringify(right.run.inputs[k]) ?? "—"}</p>)}
    <h3 className="font-semibold">{zh ? "逐样本对比" : "Sample comparison"}</h3>
    <div className="flex gap-3">
      <select aria-label={zh ? "指标" : "Metric"} value={metric} onChange={e => { setMetric(e.target.value); setPage(0); }}>
        {metrics.map(m => <option key={m.metric_key}>{m.metric_key}</option>)}
      </select>
      {result.comparable && <select aria-label={zh ? "变化" : "Change"} value={filter} onChange={e => { setFilter(e.target.value); setPage(0); }}>
        {Object.entries(labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>}
    </div>
    <ul>{rows.slice(page * 20, page * 20 + 20).map(row => <li key={row.key}><button type="button" className="w-full flex justify-between py-1 text-left"
      onClick={() => setSelected(row.key)}><span className="underline">{row.key}</span>{result.comparable && <span>{labels[row.change]}</span>}</button></li>)}</ul>
    {rows.length === 0 && <p>{zh ? "没有匹配的样本" : "No matching samples"}</p>}
    {rows.length > 20 && <div className="flex gap-3">
      <button disabled={!page} onClick={() => setPage(page - 1)}>{zh ? "上一页" : "Previous"}</button>
      {page + 1} / {Math.ceil(rows.length / 20)}
      <button disabled={(page + 1) * 20 >= rows.length} onClick={() => setPage(page + 1)}>{zh ? "下一页" : "Next"}</button>
    </div>}
    {current && <article className="rounded-xl border p-3">
      <strong>{current.key}</strong>
      {[{ report: left, prediction: current.a, label: zh ? "基线" : "Baseline" },
        { report: right, prediction: current.b, label: zh ? "候选" : "Candidate" }].map(({ report, prediction, label }, i) => (
        <div key={label} className="mt-2">
          <h4>{label}</h4>
          {prediction ? <>
            <div>{zh ? "参考" : "Reference"}<StructuredFields data={prediction.reference_payload} locale={locale} /></div>
            <div>{zh ? "预测" : "Prediction"}<StructuredFields data={prediction.prediction_payload} locale={locale} /></div>
            {metric && <p>{metric}: {String(prediction.sample_metrics[metric] ?? "—")}</p>}
            {typeof report.run.request_snapshot.dataset_id === "string" &&
              (i === 0 || current.a?.source_item_id !== prediction.source_item_id) &&
              <InputPreview workspaceId={workspaceId} datasetId={report.run.request_snapshot.dataset_id}
                versionId={report.run.dataset_version_id} itemId={prediction.source_item_id} locale={locale} />}
          </> : "—"}
        </div>))}
    </article>}
  </section>;
}
