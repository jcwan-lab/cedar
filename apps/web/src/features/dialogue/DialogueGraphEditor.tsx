import { useState } from "react";
import type { Locale } from "../../core/enums";
import type { DialogueEdge, DialogueGraph, DialogueNode } from "../../core/types/dialogue";

interface DialogueGraphEditorProps {
  graph: DialogueGraph;
  locale: Locale;
  readOnly?: boolean;
  onChange: (next: DialogueGraph) => void;
}

const copy = {
  en: {
    canvasTitle: "Dialogue Graph Canvas",
    undo: "Undo",
    nodesTitle: "Node Inspector",
    edgesTitle: "Explicit Edges & Ports",
    textLabel: "Message Content",
    portLabel: "Ports",
    orderLabel: "Order",
  },
  "zh-CN": {
    canvasTitle: "多轮对话图画布",
    undo: "撤销",
    nodesTitle: "节点编辑面板",
    edgesTitle: "显式边与端口列表",
    textLabel: "消息正文",
    portLabel: "端口",
    orderLabel: "分支顺序",
  },
} as const;

export function DialogueGraphEditor({
  graph,
  locale,
  readOnly = false,
  onChange,
}: DialogueGraphEditorProps) {
  const t = copy[locale];
  const [selectedNodeId, setSelectedNodeId] = useState<string>(graph.nodes[0]?.id ?? "");
  const [history, setHistory] = useState<DialogueGraph[]>([]);
  const [composing, setComposing] = useState(false);

  const selectedNode = graph.nodes.find(n => n.id === selectedNodeId) ?? graph.nodes[0] ?? null;

  function commitGraph(next: DialogueGraph) {
    setHistory(prev => [...prev.slice(-20), graph]);
    onChange(next);
  }

  function handleUndo() {
    if (history.length === 0) return;
    const prev = history[history.length - 1];
    setHistory(h => h.slice(0, -1));
    onChange(prev);
  }

  function updateNode(nodeId: string, updater: (node: DialogueNode) => DialogueNode) {
    commitGraph({
      ...graph,
      nodes: graph.nodes.map(n => (n.id === nodeId ? updater(n) : n)),
    });
  }

  function updateEdge(edgeId: string, updater: (edge: DialogueEdge) => DialogueEdge) {
    commitGraph({
      ...graph,
      edges: graph.edges.map(e => (e.id === edgeId ? updater(e) : e)),
    });
  }

  const nodeById = new Map(graph.nodes.map(n => [n.id, n]));

  return (
    <div className="dialogue-editor">
      <div className="template-item-head">
        <strong>{t.canvasTitle}</strong>
        {!readOnly && (
          <button type="button" className="ghost-btn" disabled={history.length === 0} onClick={handleUndo}>
            {t.undo} ({history.length})
          </button>
        )}
      </div>

      <svg className="dialogue-canvas" viewBox="0 0 560 360" role="img" aria-label={t.canvasTitle}>
        {graph.edges.map(edge => {
          const src = nodeById.get(edge.source);
          const tgt = nodeById.get(edge.target);
          if (!src || !tgt) return null;
          const isLateral = edge.kind === "lateral";
          return (
            <line
              key={edge.id}
              x1={src.position.x + 80}
              y1={src.position.y + 24}
              x2={tgt.position.x + 80}
              y2={tgt.position.y + 24}
              stroke={isLateral ? "var(--cedar-accent)" : "var(--cedar-primary)"}
              strokeWidth={2}
              strokeDasharray={isLateral ? "5 4" : undefined}
            />
          );
        })}
        {graph.nodes.map(node => {
          const isSelected = node.id === selectedNode?.id;
          return (
            <g
              key={node.id}
              transform={`translate(${node.position.x}, ${node.position.y})`}
              onClick={() => setSelectedNodeId(node.id)}
              style={{ cursor: "pointer" }}
            >
              <rect
                width={160}
                height={48}
                rx={10}
                fill={isSelected ? "var(--cedar-primary-soft)" : "var(--cedar-surface)"}
                stroke={isSelected ? "var(--cedar-primary)" : "var(--cedar-border)"}
                strokeWidth={isSelected ? 2 : 1}
              />
              <text x={10} y={18} fontSize={11} fontWeight={700} fill="var(--cedar-primary)">
                {node.id} · {node.role}
              </text>
              <text x={10} y={36} fontSize={11} fill="var(--cedar-text)">
                {(node.text ?? "").slice(0, 20)}
              </text>
            </g>
          );
        })}
      </svg>

      {selectedNode && (
        <div className="dialogue-inspector">
          <h4>{t.nodesTitle}: {selectedNode.id} ({selectedNode.role})</h4>
          <p className="muted">{t.portLabel}: {selectedNode.ports.join(", ")}</p>
          <label className="field">
            <span>{t.textLabel}</span>
            <textarea
              className="json-input"
              rows={3}
              readOnly={readOnly}
              value={selectedNode.text ?? ""}
              onCompositionStart={() => setComposing(true)}
              onCompositionEnd={e => {
                setComposing(false);
                if (!readOnly) {
                  const val = e.currentTarget.value;
                  updateNode(selectedNode.id, n => ({ ...n, text: val }));
                }
              }}
              onChange={e => {
                if (readOnly) return;
                const val = e.target.value;
                if (composing) {
                  onChange({
                    ...graph,
                    nodes: graph.nodes.map(n => (n.id === selectedNode.id ? { ...n, text: val } : n)),
                  });
                } else {
                  updateNode(selectedNode.id, n => ({ ...n, text: val }));
                }
              }}
            />
          </label>
        </div>
      )}

      <div className="dialogue-edges">
        <h4>{t.edgesTitle}</h4>
        <ul>
          {graph.edges.map(edge => (
            <li key={edge.id} className="dialogue-edge-row">
              <code>
                {edge.id}: {edge.source}({edge.source_port}) → {edge.target}({edge.target_port}) [{edge.kind}]
              </code>
              {!readOnly && (
                <label>
                  {t.orderLabel}
                  <input
                    type="number"
                    min={0}
                    value={edge.order}
                    onChange={e => {
                      const nextOrder = Number.parseInt(e.target.value, 10) || 0;
                      updateEdge(edge.id, cur => ({ ...cur, order: nextOrder }));
                    }}
                    style={{ width: "3.5rem", marginLeft: ".35rem" }}
                  />
                </label>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
