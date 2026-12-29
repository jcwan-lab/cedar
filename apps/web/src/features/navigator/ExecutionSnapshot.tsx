import { useEffect, useState } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { getEvaluationPipeline } from "../../core/api/evaluation";
import type { ArgoPipelineSnapshot } from "../../core/types/evaluation";
import type { Locale } from "../../core/enums";
import type { EvaluationSelection } from "../../core/types/navigator";

// Never instantiate the interactive pipeline or its synchronization socket.
export function ExecutionSnapshot({
  workspace,
  query,
  locale,
  select,
  back,
}: {
  workspace: string;
  query: string;
  locale: Locale;
  select: (value: EvaluationSelection | null) => void;
  back: () => void;
}) {
  const params = new URLSearchParams(query);
  const task = params.get("runId"),
    attempt = params.get("attemptId");
  const [revision, refresh] = useState(0);
  const [snapshot, setSnapshot] = useState<ArgoPipelineSnapshot | null>();
  const zh = locale === "zh-CN";
  useEffect(() => {
    let active = true;
    setSnapshot(undefined);
    if (!task || !attempt) {
      setSnapshot(null);
      return;
    }
    getEvaluationPipeline(workspace, task, attempt)
      .then((result) => {
        if (!active) return;
        if (!result.ok || result.data.run_id !== task || result.data.attempt_id !== attempt) {
          setSnapshot(null);
          return;
        }
        setSnapshot(result.data);
        select({ task_id: task, attempt_id: attempt });
      })
      .catch(() => {
        if (active) setSnapshot(null);
      });
    return () => {
      active = false;
      select(null);
    };
  }, [workspace, task, attempt, revision, select]);
  return (
    <section className="space-y-5 max-w-3xl">
      <div className="flex items-center justify-between">
        <button onClick={back} className="flex items-center gap-2">
          <ArrowLeft size={16} />
          {zh ? "返回评估列表" : "Evaluations"}
        </button>
        <button
          disabled={snapshot === undefined}
          onClick={() => refresh((n) => n + 1)}
          className="flex items-center gap-2 text-cedar-primary"
        >
          <RefreshCw size={16} />
          {zh ? "刷新快照" : "Refresh snapshot"}
        </button>
      </div>
      <h1 className="text-xl font-semibold">{zh ? "流水线快照" : "Pipeline snapshot"}</h1>
      {!snapshot ? (
        <p role="status">{snapshot === undefined ? "…" : zh ? "无法查看该执行。" : "Attempt unavailable."}</p>
      ) : (
        <div id={"nav-target-" + snapshot.attempt_id} className="rounded-2xl border border-cedar-border bg-white p-5">
          <p className="font-semibold">
            {task?.slice(0, 8)} · #{snapshot.attempt_number} · {snapshot.status}
          </p>
          <time className="text-sm text-cedar-muted">{new Date(snapshot.updated_at).toLocaleString(locale)}</time>
          <ol className="mt-5 divide-y divide-cedar-border">
            {snapshot.nodes.map((n, i) => (
              <li key={n.id} className="flex justify-between gap-6 py-3">
                <span>
                  {i + 1}. {n.name}
                </span>
                <strong>{n.phase}</strong>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
