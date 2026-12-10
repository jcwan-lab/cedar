import { useEffect, useState } from "react";
import { buildEvaluationWsUrl } from "../../core/api/evaluation";
import type { Locale } from "../../core/enums";
import type { ArgoPipelineNode, ArgoPipelineSnapshot } from "../../core/types/evaluation";

interface ArgoPipelinePanelProps {
  workspaceId: string;
  runId: string;
  autoTrigger?: boolean;
  locale: Locale;
  onComplete?: () => void;
  onOpenOutputs: (runId: string) => void;
  onClose: () => void;
}

const PHASE_COLORS: Record<string, { fill: string; stroke: string; text: string }> = {
  Succeeded: { fill: "#ECFDF5", stroke: "#10B981", text: "#065F46" },
  Running: { fill: "#EEF2FF", stroke: "#6366F1", text: "#3730A3" },
  Pending: { fill: "#F8FAFC", stroke: "#94A3B8", text: "#475569" },
  Failed: { fill: "#FEF2F2", stroke: "#EF4444", text: "#991B1B" },
  Error: { fill: "#FEF2F2", stroke: "#EF4444", text: "#991B1B" },
  Stopped: { fill: "#FFFBEB", stroke: "#F59E0B", text: "#92400E" },
};

export function ArgoPipelinePanel({
  workspaceId,
  runId,
  autoTrigger = false,
  locale,
  onComplete,
  onOpenOutputs,
  onClose,
}: ArgoPipelinePanelProps) {
  const [snapshot, setSnapshot] = useState<ArgoPipelineSnapshot | null>(null);
  const [selectedNode, setSelectedNode] = useState<ArgoPipelineNode | null>(null);
  const [wsState, setWsState] = useState<"connecting" | "live" | "completed" | "error">("connecting");
  const [wsError, setWsError] = useState<string | null>(null);

  const isZh = locale === "zh-CN";

  useEffect(() => {
    setWsState("connecting");
    setWsError(null);
    const url = buildEvaluationWsUrl(workspaceId, runId, { autoTrigger });
    const socket = new WebSocket(url);

    socket.onopen = () => {
      setWsState("live");
    };

    socket.onmessage = event => {
      try {
        const msg = JSON.parse(String(event.data)) as ArgoPipelineSnapshot;
        if (msg.type === "access_revoked") {
          setWsError(isZh ? "测试集目录权限已撤回，实时通道已断开。" : "Dataset folder access revoked.");
          setWsState("error");
          return;
        }
        setSnapshot(msg);
        if (msg.nodes.length > 0) {
          setSelectedNode(prev => msg.nodes.find(n => n.id === prev?.id) ?? msg.nodes[msg.nodes.length - 1]);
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

    return () => {
      socket.close();
    };
  }, [workspaceId, runId, autoTrigger]);

  const nodes = snapshot?.nodes ?? [];
  const nodeWidth = 176;
  const nodeHeight = 68;
  const gapX = 64;
  const startX = 28;
  const startY = 32;
  const svgWidth = Math.max(540, startX * 2 + nodes.length * nodeWidth + Math.max(0, nodes.length - 1) * gapX);
  const posById = new Map<string, { x: number; y: number }>();
  nodes.forEach((node, idx) => {
    posById.set(node.id, { x: startX + idx * (nodeWidth + gapX), y: startY });
    posById.set(node.name, { x: startX + idx * (nodeWidth + gapX), y: startY });
  });

  return (
    <div className="module-panel argo-panel">
      <div className="row-between">
        <div>
          <h3>
            {isZh ? "Argo Pipeline 实时监控 (WebSocket)" : "Live Argo Pipeline (WebSocket)"}
            {snapshot && (
              <span className="badge primary" style={{ marginLeft: 8 }}>
                {snapshot.dataset_name} · {snapshot.dataset_version_label}
              </span>
            )}
          </h3>
          {snapshot && (
            <p className="muted">
              Workflow <code>{snapshot.argo_workflow_name}</code> · Attempt #{snapshot.attempt_number} ·{" "}
              {snapshot.runner_label} · {snapshot.model_label}
            </p>
          )}
        </div>
        <div className="row-actions">
          <span className={`badge ${wsState === "live" ? "accent" : "primary"}`}>
            {wsState === "live"
              ? isZh
                ? "WS 实时推送中"
                : "WS Live"
              : wsState === "completed"
                ? isZh
                  ? "已完成"
                  : "Completed"
                : wsState === "connecting"
                  ? isZh
                    ? "连接中..."
                    : "Connecting..."
                  : "Error"}
          </span>
          {snapshot?.is_terminal && (
            <button type="button" className="primary-button" onClick={() => onOpenOutputs(runId)}>
              {isZh ? "查看输出结果" : "View Outputs"}
            </button>
          )}
          <button type="button" className="ghost-button" onClick={onClose}>
            {isZh ? "关闭" : "Close"}
          </button>
        </div>
      </div>

      {wsError && <p className="error-banner">{wsError}</p>}

      {nodes.length > 0 && (
        <div className="argo-dag-scroll">
          <svg width={svgWidth} height={140} role="img" aria-label="Argo Pipeline DAG">
            <defs>
              <marker id="argo-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
                <path d="M 0 0 L 10 5 L 0 10 z" fill="#6366F1" />
              </marker>
            </defs>
            {nodes.flatMap(node => {
              const targetPos = posById.get(node.id);
              if (!targetPos) return [];
              return node.dependencies.map(dep => {
                const srcPos = posById.get(dep);
                if (!srcPos) return null;
                return (
                  <line
                    key={`${dep}->${node.id}`}
                    x1={srcPos.x + nodeWidth}
                    y1={srcPos.y + nodeHeight / 2}
                    x2={targetPos.x - 4}
                    y2={targetPos.y + nodeHeight / 2}
                    stroke="#6366F1"
                    strokeWidth={2}
                    markerEnd="url(#argo-arrow)"
                  />
                );
              });
            })}
            {nodes.map(node => {
              const pos = posById.get(node.id)!;
              const palette = PHASE_COLORS[node.phase] ?? PHASE_COLORS.Pending;
              const isSelected = selectedNode?.id === node.id;
              return (
                <g
                  key={node.id}
                  transform={`translate(${pos.x}, ${pos.y})`}
                  style={{ cursor: "pointer" }}
                  onClick={() => setSelectedNode(node)}
                >
                  <rect
                    width={nodeWidth}
                    height={nodeHeight}
                    rx={10}
                    fill={palette.fill}
                    stroke={palette.stroke}
                    strokeWidth={isSelected ? 3 : 1.5}
                  />
                  <text x={14} y={28} fontSize={14} fontWeight={600} fill="#1E1B4B">
                    {node.name}
                  </text>
                  <text x={14} y={50} fontSize={12} fill={palette.text}>
                    {node.phase}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}

      {selectedNode && (
        <div className="module-card">
          <strong>
            {isZh ? "节点详情" : "Node Details"}: {selectedNode.name}
          </strong>{" "}
          <span className="badge primary">{selectedNode.phase}</span>
          <p className="muted" style={{ marginTop: 6 }}>
            {selectedNode.message || (isZh ? "等待节点执行输出..." : "Waiting for node output...")}
          </p>
        </div>
      )}
    </div>
  );
}
