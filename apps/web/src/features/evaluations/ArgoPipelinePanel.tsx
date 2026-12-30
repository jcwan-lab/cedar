import { usePageLayer } from "../navigator/PageState";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Chip, Input, Switch } from "@heroui/react";
import {
  Activity,
  BarChart3,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  FileCode2,
  Loader2,
  Maximize2,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Terminal,
  Trash2,
  X,
  XCircle,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { ModalDialog } from "../../components/ModalSheet";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import {
  buildEvaluationWsUrl,
  getEvaluationNodeLogs,
  getEvaluationWorkflowYaml,
  retryEvaluationNodeApi,
} from "../../core/api/evaluation";
import type { Locale } from "../../core/enums";
import type {
  ArgoNodeLogs,
  ArgoPipelineNode,
  ArgoPipelineSnapshot,
  ArgoWorkflowYaml,
} from "../../core/types/evaluation";

interface ArgoPipelinePanelProps {
  workspaceId: string;
  runId: string;
  autoTrigger?: boolean;
  locale: Locale;
  onComplete?: () => void;
  onOpenOutputs: (runId: string) => void;
  onClose: () => void;
}

type InspectorTab = "summary" | "logs" | "io" | "manifest";

interface RetryParamRow {
  key: string;
  value: string;
}

const PHASE_PALETTE: Record<string, { bg: string; border: string; text: string; dot: string }> = {
  Succeeded: { bg: "#ecfdf5", border: "#10b981", text: "#065f46", dot: "#10b981" },
  Running: { bg: "#eef2ff", border: "#6366f1", text: "#3730a3", dot: "#6366f1" },
  Pending: { bg: "#f8fafc", border: "#cbd5e1", text: "#475569", dot: "#94a3b8" },
  Failed: { bg: "#fef2f2", border: "#ef4444", text: "#991b1b", dot: "#ef4444" },
  Error: { bg: "#fef2f2", border: "#ef4444", text: "#991b1b", dot: "#ef4444" },
  Stopped: { bg: "#fffbeb", border: "#f59e0b", text: "#92400e", dot: "#f59e0b" },
};

function formatDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt) return "—";
  const start = Date.parse(startedAt);
  const end = finishedAt ? Date.parse(finishedAt) : Date.now();
  if (Number.isNaN(start) || Number.isNaN(end)) return "—";
  const sec = Math.max(0, (end - start) / 1000);
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const min = Math.floor(sec / 60);
  const rem = Math.round(sec % 60);
  return `${min}m ${rem}s`;
}

export function ArgoPipelinePanel({
  workspaceId,
  runId,
  autoTrigger = false,
  locale,
  onComplete,
  onOpenOutputs,
  onClose,
}: ArgoPipelinePanelProps) {
  const isZh = locale === "zh-CN";

  const [snapshot, setSnapshot] = useState<ArgoPipelineSnapshot | null>(null);
  const [selectedNode, setSelectedNode] = useState<ArgoPipelineNode | null>(null);
  const [wsState, setWsState] = useState<"connecting" | "live" | "completed" | "error">("connecting");
  const [wsError, setWsError] = useState<string | null>(null);
  const [streamEpoch, setStreamEpoch] = useState(0);

  // DAG zoom
  const [zoom, setZoom] = useState(1);

  // Right Native Argo Node Inspector Drawer (closed by default; defaults to Summary when a node is clicked)
  const [inspectorOpen, setInspectorOpen] = useState(false);
  usePageLayer(inspectorOpen && selectedNode && snapshot?.attempt_id
    ? {view: "pipeline", node: selectedNode.name, node_attempt_id: snapshot.attempt_id}
    : null, undefined, 4);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("summary");
  const [nodeLogs, setNodeLogs] = useState<ArgoNodeLogs | null>(null);
  const [logsLoading, setLogsLoading] = useState(false);
  const [logSearch, setLogSearch] = useState("");
  const [logWrap, setLogWrap] = useState(true);
  const [copiedLogs, setCopiedLogs] = useState(false);

  // Workflow YAML Modal
  const [yamlOpen, setYamlOpen] = useState(false);
  const [yamlData, setYamlData] = useState<ArgoWorkflowYaml | null>(null);
  const [yamlLoading, setYamlLoading] = useState(false);
  const [copiedYaml, setCopiedYaml] = useState(false);

  // Native Argo Node Retry Modal (with Parameters & restartSuccessful)
  const [retryTargetNode, setRetryTargetNode] = useState<string | null>(null);
  const [restartSuccessful, setRestartSuccessful] = useState(true);
  const [nodeFieldSelector, setNodeFieldSelector] = useState("");
  const [retryParams, setRetryParams] = useState<RetryParamRow[]>([]);
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);

  useEffect(() => {
    setWsState("connecting");
    setWsError(null);
    const url = buildEvaluationWsUrl(workspaceId, runId, { autoTrigger });
    const socket = new WebSocket(url);

    socket.onopen = () => setWsState("live");

    socket.onmessage = event => {
      try {
        const msg = JSON.parse(String(event.data)) as ArgoPipelineSnapshot;
        if (msg.type === "access_revoked") {
          setWsError(isZh ? "测试集目录权限已撤回，实时连接已断开。" : "Dataset folder access revoked.");
          setWsState("error");
          return;
        }
        setSnapshot(msg);
        if (msg.nodes.length > 0) {
          setSelectedNode(prev => (prev ? (msg.nodes.find(n => n.id === prev.id) ?? null) : null));
        }
        if (msg.type === "pipeline_complete" || msg.is_terminal) {
          setWsState("completed");
          onComplete?.();
        }
      } catch {
        setWsError("Invalid WebSocket payload");
      }
    };

    socket.onerror = () => {
      setWsState("error");
      setWsError(isZh ? "WebSocket 实时连接异常" : "WebSocket stream error");
    };

    return () => socket.close();
  }, [workspaceId, runId, autoTrigger, streamEpoch]);

  const loadSelectedNodeLogs = useCallback(async () => {
    if (!selectedNode || !snapshot) return;
    setLogsLoading(true);
    const res = await getEvaluationNodeLogs(workspaceId, runId, selectedNode.name, snapshot.attempt_id);
    setLogsLoading(false);
    if (res.ok) setNodeLogs(res.data);
  }, [workspaceId, runId, selectedNode, snapshot]);

  useEffect(() => {
    if (inspectorOpen && selectedNode && snapshot) {
      void loadSelectedNodeLogs();
    }
  }, [inspectorOpen, selectedNode?.id, snapshot?.attempt_id, snapshot?.status, loadSelectedNodeLogs]);

  async function handleOpenYaml() {
    setYamlOpen(true);
    setYamlLoading(true);
    const res = await getEvaluationWorkflowYaml(workspaceId, runId, snapshot?.attempt_id);
    setYamlLoading(false);
    if (res.ok) setYamlData(res.data);
  }

  function openRetryDialog(nodeName: string) {
    setRetryTargetNode(nodeName);
    setRestartSuccessful(true);
    setNodeFieldSelector(`name=${nodeName}`);
    setRetryError(null);

    // Pre-populate editable parameters from current node inputs
    const baseInputs = nodeLogs?.inputs ?? {};
    const rows: RetryParamRow[] = Object.entries(baseInputs)
      .filter(([k]) => k !== "dataset_version" && k !== "manifest_digest")
      .map(([key, val]) => ({
        key,
        value: typeof val === "string" ? val : JSON.stringify(val),
      }));
    setRetryParams(rows);
  }

  async function handleConfirmRetry() {
    if (!retryTargetNode) return;
    setRetrying(true);
    setRetryError(null);
    const parsedParams: Record<string, unknown> = {};
    for (const row of retryParams) {
      const k = row.key.trim();
      if (!k) continue;
      const raw = row.value.trim();
      if (raw === "true") parsedParams[k] = true;
      else if (raw === "false") parsedParams[k] = false;
      else if (raw !== "" && !Number.isNaN(Number(raw))) parsedParams[k] = Number(raw);
      else parsedParams[k] = raw;
    }
    const res = await retryEvaluationNodeApi(workspaceId, runId, retryTargetNode, {
      restart_successful: restartSuccessful,
      node_field_selector: nodeFieldSelector.trim() || undefined,
      parameters: parsedParams,
    });
    setRetrying(false);
    if (!res.ok) {
      setRetryError(res.error?.message ?? "Retry failed");
      return;
    }
    setSnapshot(res.data);
    setRetryTargetNode(null);
    setStreamEpoch(e => e + 1);
    onComplete?.();
  }

  const filteredLogs = useMemo(() => {
    const lines = nodeLogs?.logs ?? [];
    if (!logSearch.trim()) return lines;
    const q = logSearch.trim().toLowerCase();
    return lines.filter(l => l.toLowerCase().includes(q));
  }, [nodeLogs, logSearch]);

  const nodes = snapshot?.nodes ?? [];
  const nodeW = 204;
  const nodeH = 78;
  const gapX = 68;
  const padX = 28;
  const padY = 28;
  const svgW = Math.max(600, padX * 2 + nodes.length * nodeW + Math.max(0, nodes.length - 1) * gapX);
  const posById = new Map<string, { x: number; y: number }>();
  nodes.forEach((n, i) => {
    const pos = { x: padX + i * (nodeW + gapX), y: padY };
    posById.set(n.id, pos);
    posById.set(n.name, pos);
  });

  return (
    <div className="rounded-2xl border border-indigo-200 bg-cedar-surface shadow-[0_8px_30px_rgba(99,102,241,0.08)] overflow-hidden">
      {/* Top Native Argo Workflow Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-cedar-separator bg-gradient-to-r from-[#f8f7ff] to-[#fffafb] px-5 py-3.5">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Activity className="h-4 w-4 text-cedar-primary" />
            <h3 className="text-sm font-bold text-cedar-ink">
              {isZh ? "Argo Pipeline 实时控制台" : "Argo Workflow Pipeline"}
            </h3>
            {snapshot && (
              <Chip size="sm" variant="soft" color="accent">
                {snapshot.dataset_name} · {snapshot.dataset_version_label}
              </Chip>
            )}
            <Chip
              size="sm"
              variant="soft"
              color={
                wsState === "live"
                  ? "accent"
                  : wsState === "completed"
                    ? "success"
                    : wsState === "error"
                      ? "danger"
                      : "warning"
              }
            >
              {wsState === "live"
                ? isZh
                  ? "● 实时推送中"
                  : "● Live Stream"
                : wsState === "completed"
                  ? isZh
                    ? "已完成"
                    : "Completed"
                  : wsState === "connecting"
                    ? isZh
                      ? "连接中..."
                      : "Connecting..."
                    : "Error"}
            </Chip>
          </div>
          {snapshot && (
            <p className="text-xs text-cedar-muted">
              Workflow <span className="font-mono text-cedar-ink">{snapshot.argo_workflow_name}</span> (
              <span className="font-mono">{snapshot.argo_namespace}</span>) · Attempt #{snapshot.attempt_number} ·{" "}
              {snapshot.runner_label} · {snapshot.model_label}
            </p>
          )}
        </div>

        {/* Native Argo Toolbar Actions: YAML, Retry, Outputs, Close */}
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onPress={() => void handleOpenYaml()}>
            <FileCode2 className="h-3.5 w-3.5" />
            {isZh ? "查看 YAML" : "View YAML"}
          </Button>
          {selectedNode && (
            <Button size="sm" variant="secondary" onPress={() => openRetryDialog(selectedNode.name)}>
              <RotateCcw className="h-3.5 w-3.5" />
              {isZh ? `重试节点 (${selectedNode.name})` : `Retry (${selectedNode.name})`}
            </Button>
          )}
          {snapshot?.is_terminal && (
            <Button size="sm" variant="primary" onPress={() => onOpenOutputs(runId)}>
              <BarChart3 className="h-3.5 w-3.5" />
              {isZh ? "查看输出结果" : "View Outputs"}
            </Button>
          )}
          <Button isIconOnly size="sm" variant="ghost" onPress={onClose} aria-label="Close pipeline">
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {wsError && (
        <div className="mx-5 mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700">
          {wsError}
        </div>
      )}

      {/* Main Split Workspace: Left Interactive DAG + Right Native Argo Node Drawer */}
      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Left: Interactive DAG Canvas */}
        <div
          className={`${inspectorOpen && selectedNode ? "lg:col-span-6 xl:col-span-7" : "lg:col-span-12"} relative p-5 bg-cedar-bg border-b lg:border-b-0 lg:border-r border-cedar-separator`}
          style={{
            backgroundImage: "radial-gradient(circle, var(--cedar-field-border) 1px, transparent 1px)",
            backgroundSize: "18px 18px",
          }}
        >
          <div className="mb-3 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "点击任意节点查看日志、参数或发起单节点 Retry" : "Click any node to inspect logs, I/O, or retry"}
            </span>
            <div className="flex items-center gap-1 rounded-xl border border-cedar-border bg-cedar-surface px-1.5 py-0.5">
              <Button isIconOnly size="sm" variant="ghost" onPress={() => setZoom(z => Math.max(0.6, Number((z - 0.1).toFixed(2))))} aria-label="Zoom out">
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <span className="w-9 text-center font-mono text-[11px] text-cedar-ink">{Math.round(zoom * 100)}%</span>
              <Button isIconOnly size="sm" variant="ghost" onPress={() => setZoom(z => Math.min(1.5, Number((z + 0.1).toFixed(2))))} aria-label="Zoom in">
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
              <Button isIconOnly size="sm" variant="ghost" onPress={() => setZoom(1)} aria-label="Reset zoom">
                <Maximize2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-cedar-separator bg-cedar-surface/80 p-3 min-h-[240px] flex items-center">
            {nodes.length > 0 && (
              <svg
                width={svgW * zoom}
                height={146 * zoom}
                viewBox={`0 0 ${svgW} 146`}
                role="img"
                aria-label="Argo Pipeline DAG"
              >
                <defs>
                  <marker id="cedar-argo-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                    <path d="M 0 0 L 10 5 L 0 10 z" fill="#6366f1" />
                  </marker>
                </defs>
                {nodes.flatMap(node => {
                  const dst = posById.get(node.id);
                  if (!dst) return [];
                  return node.dependencies.map(dep => {
                    const src = posById.get(dep);
                    if (!src) return null;
                    const x1 = src.x + nodeW;
                    const y1 = src.y + nodeH / 2;
                    const x2 = dst.x - 5;
                    const y2 = dst.y + nodeH / 2;
                    const midX = (x1 + x2) / 2;
                    return (
                      <path
                        key={`${dep}->${node.id}`}
                        d={`M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`}
                        fill="none"
                        stroke="#6366f1"
                        strokeWidth={2}
                        strokeDasharray={node.phase === "Running" ? "5 4" : undefined}
                        markerEnd="url(#cedar-argo-arrow)"
                      />
                    );
                  });
                })}
                {nodes.map(node => {
                  const pos = posById.get(node.id)!;
                  const p = PHASE_PALETTE[node.phase] ?? PHASE_PALETTE.Pending;
                  const selected = selectedNode?.id === node.id;
                  const dur = formatDuration(node.started_at, node.finished_at);
                  return (
                    <g
                      key={node.id}
                      transform={`translate(${pos.x}, ${pos.y})`}
                      style={{ cursor: "pointer" }}
                      onClick={() => {
                        setSelectedNode(node);
                        setInspectorTab("summary");
                        setInspectorOpen(true);
                      }}
                    >
                      <rect
                        width={nodeW}
                        height={nodeH}
                        rx={14}
                        fill={p.bg}
                        stroke={selected ? "#4f46e5" : p.border}
                        strokeWidth={selected ? 2.5 : 1.5}
                      />
                      <circle cx={20} cy={28} r={4.5} fill={p.dot} />
                      <text x={32} y={32} fontSize={14} fontWeight={650} fill="#1e1b2e">
                        {node.name}
                      </text>
                      <text x={20} y={56} fontSize={11.5} fontWeight={500} fill={p.text}>
                        {node.phase}
                      </text>
                      <text x={nodeW - 14} y={56} textAnchor="end" fontSize={11} fill="#64607a">
                        {dur}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </div>

        {/* Right: Native Argo Node Inspector Drawer (Summary / Logs / I/O / Manifest) */}
        {inspectorOpen && selectedNode && (
          <div className="lg:col-span-6 xl:col-span-5 flex flex-col bg-cedar-surface min-h-[380px]">
            {/* Node Drawer Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator bg-cedar-surface-subtle px-4 py-3">
              <div className="flex items-center gap-2 min-w-0">
                {selectedNode.phase === "Succeeded" ? (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
                ) : selectedNode.phase === "Failed" ? (
                  <XCircle className="h-4 w-4 shrink-0 text-red-500" />
                ) : selectedNode.phase === "Running" ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin text-cedar-primary" />
                ) : (
                  <Clock className="h-4 w-4 shrink-0 text-cedar-subtle" />
                )}
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-xs font-bold text-cedar-ink">{selectedNode.name}</span>
                    <Chip
                      size="sm"
                      variant="soft"
                      color={
                        selectedNode.phase === "Succeeded"
                          ? "success"
                          : selectedNode.phase === "Failed"
                            ? "danger"
                            : "accent"
                      }
                    >
                      {selectedNode.phase}
                    </Chip>
                  </div>
                  {nodeLogs && (
                    <div className="truncate font-mono text-[10px] text-cedar-subtle">
                      Pod: {nodeLogs.pod_name}
                    </div>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="primary" onPress={() => openRetryDialog(selectedNode.name)}>
                  <RotateCcw className="h-3 w-3" />
                  {isZh ? "节点重试" : "Retry Node"}
                </Button>
                <Button isIconOnly size="sm" variant="ghost" onPress={() => setInspectorOpen(false)} aria-label="Collapse inspector">
                  <X className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>

            {/* 4 Native Argo Tabs */}
            <div className="flex items-center gap-5 border-b border-cedar-separator px-4">
              {(
                [
                  ["summary", isZh ? "摘要 (Summary)" : "SUMMARY"],
                  ["logs", isZh ? "日志 (Logs)" : "LOGS"],
                  ["io", isZh ? "输入/输出" : "INPUTS / OUTPUTS"],
                  ["manifest", "MANIFEST"],
                ] as [InspectorTab, string][]
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setInspectorTab(key)}
                  className={`-mb-px border-b-2 py-2.5 text-[11px] font-semibold tracking-wide transition-colors ${
                    inspectorTab === key
                      ? "border-cedar-primary text-cedar-primary"
                      : "border-transparent text-cedar-muted hover:text-cedar-ink"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {/* Tab Content */}
            <div className="flex-1 p-4 overflow-y-auto max-h-[420px]">
              {inspectorTab === "summary" && (
                <dl className="grid grid-cols-[100px_1fr] gap-y-2.5 text-xs">
                  <dt className="text-cedar-muted">Node Name</dt>
                  <dd className="font-mono font-semibold text-cedar-ink">{selectedNode.name}</dd>
                  <dt className="text-cedar-muted">Pod</dt>
                  <dd className="font-mono text-cedar-ink break-all">{nodeLogs?.pod_name ?? "—"}</dd>
                  <dt className="text-cedar-muted">Container</dt>
                  <dd className="font-mono text-cedar-ink">{nodeLogs?.container_name ?? "main"}</dd>
                  <dt className="text-cedar-muted">Image</dt>
                  <dd className="font-mono text-[11px] text-cedar-ink break-all">{nodeLogs?.image ?? "cedar/runner:default"}</dd>
                  <dt className="text-cedar-muted">Started</dt>
                  <dd className="text-cedar-ink">{selectedNode.started_at ? new Date(selectedNode.started_at).toLocaleString() : "—"}</dd>
                  <dt className="text-cedar-muted">Finished</dt>
                  <dd className="text-cedar-ink">{selectedNode.finished_at ? new Date(selectedNode.finished_at).toLocaleString() : "—"}</dd>
                  <dt className="text-cedar-muted">Duration</dt>
                  <dd className="font-mono text-cedar-ink">{formatDuration(selectedNode.started_at, selectedNode.finished_at)}</dd>
                  <dt className="text-cedar-muted">Dependencies</dt>
                  <dd className="font-mono text-cedar-ink">
                    {selectedNode.dependencies.length > 0 ? selectedNode.dependencies.join(", ") : "none (root)"}
                  </dd>
                  <dt className="text-cedar-muted">Message</dt>
                  <dd className="text-cedar-ink">{selectedNode.message || "—"}</dd>
                </dl>
              )}

              {inspectorTab === "logs" && (
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="relative flex-1 min-w-[160px]">
                      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cedar-subtle" />
                      <Input
                        value={logSearch}
                        onChange={e => setLogSearch(e.target.value)}
                        placeholder={isZh ? "过滤日志关键词..." : "Filter logs..."}
                        className="w-full pl-8 text-xs"
                      />
                    </div>
                    <div className="flex items-center gap-1">
                      <Button size="sm" variant="ghost" onPress={() => setLogWrap(w => !w)}>
                        {logWrap ? "Wrap: ON" : "Wrap: OFF"}
                      </Button>
                      <Button isIconOnly size="sm" variant="ghost" onPress={() => void loadSelectedNodeLogs()} aria-label="Refresh logs">
                        <RefreshCw className={`h-3.5 w-3.5 ${logsLoading ? "animate-spin" : ""}`} />
                      </Button>
                      <Button
                        isIconOnly
                        size="sm"
                        variant="ghost"
                        aria-label="Copy logs"
                        onPress={() => {
                          void navigator.clipboard.writeText(filteredLogs.join("\n")).then(() => {
                            setCopiedLogs(true);
                            setTimeout(() => setCopiedLogs(false), 1500);
                          });
                        }}
                      >
                        {copiedLogs ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                      </Button>
                      <Button
                        isIconOnly
                        size="sm"
                        variant="ghost"
                        aria-label="Download logs"
                        onPress={() => {
                          const blob = new Blob([filteredLogs.join("\n")], { type: "text/plain" });
                          const url = URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = url;
                          a.download = `${nodeLogs?.pod_name ?? selectedNode.name}.log`;
                          a.click();
                          URL.revokeObjectURL(url);
                        }}
                      >
                        <Download className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>

                  {/* Dark Argo Console Output */}
                  <div className="rounded-xl border border-slate-800 bg-[#181825] p-3 font-mono text-[11px] leading-5 text-slate-200 max-h-[290px] overflow-auto">
                    {logsLoading && !nodeLogs ? (
                      <div className="flex items-center gap-2 text-slate-400">
                        <Terminal className="h-3.5 w-3.5" />
                        <span>{isZh ? "正在拉取容器日志..." : "Streaming pod logs..."}</span>
                      </div>
                    ) : filteredLogs.length === 0 ? (
                      <div className="text-slate-500">{isZh ? "暂无匹配日志" : "No matching log lines"}</div>
                    ) : (
                      filteredLogs.map((line, i) => (
                        <div key={i} className={`flex gap-3 ${logWrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"}`}>
                          <span className="select-none text-slate-500 w-6 text-right shrink-0">{i + 1}</span>
                          <span>{line}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}

              {inspectorTab === "io" && (
                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-cedar-muted">
                      {isZh ? "输入参数（Inputs）" : "Inputs / Parameters"}
                    </div>
                    <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-3">
                      <StructuredFields data={nodeLogs?.inputs ?? {}} />
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-cedar-muted">
                      {isZh ? "节点输出（Outputs）" : "Outputs"}
                    </div>
                    <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-3">
                      <StructuredFields data={nodeLogs?.outputs ?? {}} />
                    </div>
                  </div>
                </div>
              )}

              {inspectorTab === "manifest" && (
                <pre className="rounded-xl border border-cedar-border bg-cedar-bg p-3 font-mono text-[11px] leading-5 text-cedar-ink overflow-auto max-h-[320px]">
                  {nodeLogs?.node_yaml || "# No node manifest available"}
                </pre>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Full Workflow YAML Modal */}
      <ModalDialog
        open={yamlOpen}
        onClose={() => setYamlOpen(false)}
        maxWidthClass="max-w-4xl"
        title={isZh ? `Argo Workflow YAML · ${yamlData?.workflow_name ?? ""}` : `Argo Workflow Manifest · ${yamlData?.workflow_name ?? ""}`}
        subtitle={
          yamlData
            ? `Namespace: ${yamlData.namespace} · Attempt #${yamlData.attempt_number} · Spec Digest: ${yamlData.spec_digest.slice(0, 16)}…`
            : undefined
        }
        footer={
          <>
            <Button
              size="sm"
              variant="secondary"
              isDisabled={!yamlData}
              onPress={() => {
                if (!yamlData) return;
                void navigator.clipboard.writeText(yamlData.yaml).then(() => {
                  setCopiedYaml(true);
                  setTimeout(() => setCopiedYaml(false), 1500);
                });
              }}
            >
              {copiedYaml ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedYaml ? (isZh ? "已复制" : "Copied") : isZh ? "复制 YAML" : "Copy YAML"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              isDisabled={!yamlData}
              onPress={() => {
                if (!yamlData) return;
                const blob = new Blob([yamlData.yaml], { type: "application/x-yaml" });
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `${yamlData.workflow_name}.yaml`;
                a.click();
                URL.revokeObjectURL(url);
              }}
            >
              <Download className="h-3.5 w-3.5" />
              {isZh ? "下载 .yaml" : "Download .yaml"}
            </Button>
            <Button size="sm" variant="primary" onPress={() => setYamlOpen(false)}>
              {isZh ? "关闭" : "Close"}
            </Button>
          </>
        }
      >
        {yamlLoading ? (
          <div className="py-10 text-center text-xs text-cedar-muted">
            {isZh ? "正在生成 Argo Workflow YAML..." : "Loading Argo Workflow YAML..."}
          </div>
        ) : (
          <pre className="max-h-[60vh] overflow-auto rounded-xl border border-slate-800 bg-[#181825] p-4 font-mono text-xs leading-5 text-slate-100">
            {yamlData?.yaml ?? "# Unable to load YAML"}
          </pre>
        )}
      </ModalDialog>

      {/* Native Argo Node-Level Retry Dialog (with restartSuccessful + Parameter Overrides) */}
      <ModalDialog
        open={Boolean(retryTargetNode)}
        onClose={() => setRetryTargetNode(null)}
        maxWidthClass="max-w-xl"
        title={isZh ? `节点级重试 · ${retryTargetNode ?? ""}` : `Retry Workflow Node · ${retryTargetNode ?? ""}`}
        subtitle={
          isZh
            ? "参照原生 Argo Workflows Retry 语义：支持选择是否重跑已成功节点，并覆盖本次运行的业务参数。"
            : "Native Argo Workflows retry: configure restartSuccessful, nodeFieldSelector, and parameter overrides."
        }
        footer={
          <>
            <Button size="sm" variant="ghost" onPress={() => setRetryTargetNode(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button size="sm" variant="primary" isDisabled={retrying} onPress={() => void handleConfirmRetry()}>
              <RotateCcw className={`h-3.5 w-3.5 ${retrying ? "animate-spin" : ""}`} />
              {retrying ? (isZh ? "正在提交重试..." : "Submitting Retry...") : isZh ? "确认重试" : "Retry Now"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {retryError && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {retryError}
            </div>
          )}

          <div className="flex items-center justify-between rounded-xl border border-cedar-separator bg-cedar-bg px-4 py-3">
            <div>
              <div className="text-xs font-semibold text-cedar-ink">restartSuccessful</div>
              <div className="text-[11px] text-cedar-muted">
                {isZh ? "同时重新执行匹配该选择器的已成功节点" : "Restart successful nodes matching nodeFieldSelector"}
              </div>
            </div>
            <Switch isSelected={restartSuccessful} onChange={setRestartSuccessful} aria-label="restartSuccessful" />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">nodeFieldSelector</label>
            <Input
              value={nodeFieldSelector}
              onChange={e => setNodeFieldSelector(e.target.value)}
              placeholder="e.g. name=predict"
              className="w-full font-mono text-xs"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-cedar-muted">
                {isZh ? "重试参数覆盖（Parameters）" : "Parameter Overrides"}
              </span>
              <Button
                size="sm"
                variant="secondary"
                onPress={() => setRetryParams(prev => [...prev, { key: "", value: "" }])}
              >
                <Plus className="h-3.5 w-3.5" />
                {isZh ? "添加参数" : "Add Parameter"}
              </Button>
            </div>

            {retryParams.length === 0 ? (
              <div className="rounded-xl border border-dashed border-cedar-border bg-cedar-bg p-3 text-center text-xs text-cedar-subtle">
                {isZh ? "默认沿用上次参数；点击右上角可覆盖或新增参数" : "Inherits current parameters. Add rows to override."}
              </div>
            ) : (
              <div className="space-y-2">
                {retryParams.map((row, idx) => (
                  <div key={idx} className="grid grid-cols-12 items-center gap-2">
                    <Input
                      className="col-span-5 font-mono text-xs"
                      placeholder="param_key"
                      value={row.key}
                      onChange={e =>
                        setRetryParams(prev => prev.map((r, i) => (i === idx ? { ...r, key: e.target.value } : r)))
                      }
                    />
                    <Input
                      className="col-span-6 font-mono text-xs"
                      placeholder="value"
                      value={row.value}
                      onChange={e =>
                        setRetryParams(prev => prev.map((r, i) => (i === idx ? { ...r, value: e.target.value } : r)))
                      }
                    />
                    <Button
                      isIconOnly
                      size="sm"
                      variant="ghost"
                      className="col-span-1"
                      onPress={() => setRetryParams(prev => prev.filter((_, i) => i !== idx))}
                      aria-label="Remove parameter"
                    >
                      <Trash2 className="h-3.5 w-3.5 text-red-500" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
