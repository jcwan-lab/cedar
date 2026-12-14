import { useMemo, useRef, useState, type MouseEvent } from "react";
import { Button, Chip, Input, TextArea } from "@heroui/react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  GitBranch,
  Maximize2,
  MessageSquare,
  Plus,
  Redo2,
  Trash2,
  Undo2,
  Wrench,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import type { Locale } from "../../core/enums";
import type { DialogueEdge, DialogueGraph, DialogueNode, DialogueRole } from "../../core/types/dialogue";
import { StructuredJsonFieldsEditor } from "./StructuredJsonFieldsEditor";

interface DialogueGraphEditorProps {
  graph: DialogueGraph;
  onChange: (next: DialogueGraph) => void;
  locale: Locale;
  readOnly?: boolean;
}

const ROLE_STYLES: Record<DialogueRole, { bg: string; text: string; border: string; label: string }> = {
  system: { bg: "bg-slate-100", text: "text-slate-700", border: "border-slate-300", label: "system" },
  user: { bg: "bg-sky-50", text: "text-sky-700", border: "border-sky-200", label: "user" },
  assistant: { bg: "bg-indigo-50", text: "text-indigo-700", border: "border-indigo-200", label: "assistant" },
  tool: { bg: "bg-amber-50", text: "text-amber-700", border: "border-amber-200", label: "tool" },
};

const NODE_W = 210;
const NODE_H = 74;

export function DialogueGraphEditor({ graph, onChange, locale, readOnly = false }: DialogueGraphEditorProps) {
  const isZh = locale === "zh-CN";
  const [selectedNodeId, setSelectedNodeId] = useState<string>(graph.nodes[0]?.id ?? "");
  const [history, setHistory] = useState<DialogueGraph[]>([]);
  const [future, setFuture] = useState<DialogueGraph[]>([]);
  const [composing, setComposing] = useState(false);

  // Floating panels & canvas viewport state
  const [showSystemPrompt, setShowSystemPrompt] = useState(true);
  const [showLineNumbers, setShowLineNumbers] = useState(true);
  const [showToolsCard, setShowToolsCard] = useState(true);
  const [showEditPanel, setShowEditPanel] = useState(true);
  const [newToolName, setNewToolName] = useState("");

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 40, y: 32 });
  const dragPanRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);

  const selectedIndex = Math.max(
    0,
    graph.nodes.findIndex(n => n.id === selectedNodeId),
  );
  const selectedNode = graph.nodes[selectedIndex] ?? graph.nodes[0] ?? null;
  const systemNode = useMemo(() => graph.nodes.find(n => n.role === "system") ?? null, [graph.nodes]);

  const branchCount = useMemo(
    () => Math.max(1, graph.edges.filter(e => e.kind === "lateral").length + 1),
    [graph.edges],
  );
  const assistantCount = useMemo(
    () => graph.nodes.filter(n => n.role === "assistant").length,
    [graph.nodes],
  );

  const nodeById = useMemo(() => new Map(graph.nodes.map(n => [n.id, n])), [graph.nodes]);

  const registeredToolNames = useMemo(() => {
    const set = new Set<string>();
    for (const tool of graph.tools ?? []) {
      const fn = tool.function as { name?: string } | undefined;
      const name = (fn?.name ?? (typeof tool.name === "string" ? tool.name : "")).trim();
      if (name) set.add(name);
    }
    return set;
  }, [graph.tools]);

  const unregisteredToolNames = useMemo(() => {
    const missing = new Set<string>();
    for (const node of graph.nodes) {
      for (const tc of node.tool_calls ?? []) {
        const fn = (tc as { function?: { name?: string }; name?: string }).function;
        const name = (fn?.name ?? (tc as { name?: string }).name ?? "").trim();
        if (name && !registeredToolNames.has(name)) {
          missing.add(name);
        }
      }
    }
    return Array.from(missing);
  }, [graph.nodes, registeredToolNames]);

  const validationIssues = useMemo<string[]>(() => {
    if (!selectedNode) return [];
    const issues: string[] = [];
    if (
      selectedNode.role === "assistant" &&
      !(selectedNode.text ?? "").trim() &&
      !(selectedNode.tool_calls && selectedNode.tool_calls.length > 0)
    ) {
      issues.push(isZh ? "Assistant 节点内容和 Tool Calls 不能同时为空" : "Assistant content and tool calls are both empty");
    }
    if (selectedNode.role === "tool" && !selectedNode.tool_call_id) {
      issues.push(isZh ? "Tool 节点缺少 tool_call_id" : "Tool node is missing tool_call_id");
    }
    for (const tc of selectedNode.tool_calls ?? []) {
      const fn = (tc as { function?: { name?: string }; name?: string }).function;
      const name = (fn?.name ?? (tc as { name?: string }).name ?? "").trim();
      if (name && !registeredToolNames.has(name)) {
        issues.push(
          isZh
            ? `调用了未注册的工具「${name}」，请先在 LLM Tool 中注册`
            : `Calls unregistered tool "${name}" — register it in LLM Tool first`,
        );
      }
    }
    return issues;
  }, [selectedNode, registeredToolNames, isZh]);

  function commitGraph(next: DialogueGraph) {
    setHistory(prev => [...prev.slice(-24), graph]);
    setFuture([]);
    onChange(next);
  }

  function handleUndo() {
    if (history.length === 0) return;
    const prev = history[history.length - 1];
    setHistory(h => h.slice(0, -1));
    setFuture(f => [graph, ...f.slice(0, 24)]);
    onChange(prev);
  }

  function handleRedo() {
    if (future.length === 0) return;
    const next = future[0];
    setFuture(f => f.slice(1));
    setHistory(h => [...h, graph]);
    onChange(next);
  }

  function updateNode(nodeId: string, updater: (node: DialogueNode) => DialogueNode, recordHistory = true) {
    const next: DialogueGraph = {
      ...graph,
      nodes: graph.nodes.map(n => (n.id === nodeId ? updater(n) : n)),
    };
    if (recordHistory) commitGraph(next);
    else onChange(next);
  }

  function updateEdge(edgeId: string, updater: (edge: DialogueEdge) => DialogueEdge) {
    commitGraph({
      ...graph,
      edges: graph.edges.map(e => (e.id === edgeId ? updater(e) : e)),
    });
  }

  function handleAddNode(kind: "next" | "lateral") {
    if (readOnly || !selectedNode) return;
    const newId = `n-${Date.now().toString(36).slice(-4)}`;
    const nextRole: DialogueRole =
      kind === "lateral"
        ? selectedNode.role
        : selectedNode.role === "user"
          ? "assistant"
          : "user";
    const newNode: DialogueNode = {
      id: newId,
      role: nextRole,
      text: "",
      position: {
        x: kind === "lateral" ? selectedNode.position.x + NODE_W + 44 : selectedNode.position.x,
        y: kind === "lateral" ? selectedNode.position.y : selectedNode.position.y + NODE_H + 46,
      },
      ports: ["top", "bottom", "left", "right"],
      weight: 1,
    };
    const siblingCount = graph.edges.filter(e => e.source === selectedNode.id && e.kind === kind).length;
    const newEdge: DialogueEdge = {
      id: `e-${Date.now().toString(36).slice(-4)}`,
      source: selectedNode.id,
      source_port: kind === "lateral" ? "right" : "bottom",
      target: newId,
      target_port: kind === "lateral" ? "left" : "top",
      kind,
      order: siblingCount,
    };
    commitGraph({
      ...graph,
      nodes: [...graph.nodes, newNode],
      edges: [...graph.edges, newEdge],
    });
    setSelectedNodeId(newId);
  }

  function handleDeleteSelectedNode() {
    if (readOnly || !selectedNode || graph.nodes.length <= 1) return;
    const remainingNodes = graph.nodes.filter(n => n.id !== selectedNode.id);
    const remainingEdges = graph.edges.filter(
      e => e.source !== selectedNode.id && e.target !== selectedNode.id,
    );
    commitGraph({
      ...graph,
      roots: graph.roots.filter(r => r !== selectedNode.id),
      nodes: remainingNodes,
      edges: remainingEdges,
    });
    setSelectedNodeId(remainingNodes[0]?.id ?? "");
  }

  function registerToolName(name: string) {
    const trimmed = name.trim();
    if (!trimmed || readOnly || registeredToolNames.has(trimmed)) return;
    const existing = graph.tools ?? [];
    commitGraph({
      ...graph,
      tools: [
        ...existing,
        {
          type: "function",
          function: {
            name: trimmed,
            description: "",
            parameters: { type: "object", properties: {} },
          },
        },
      ],
    });
  }

  function handleAddTool() {
    const trimmed = newToolName.trim();
    if (!trimmed || readOnly) return;
    registerToolName(trimmed);
    setNewToolName("");
  }

  function handleRemoveTool(idx: number) {
    if (readOnly) return;
    const nextTools = (graph.tools ?? []).filter((_, i) => i !== idx);
    commitGraph({ ...graph, tools: nextTools });
  }

  function handleCanvasMouseDown(e: MouseEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest("[data-dialogue-interactive='true']")) return;
    dragPanRef.current = { startX: e.clientX, startY: e.clientY, origX: pan.x, origY: pan.y };
  }

  function handleCanvasMouseMove(e: MouseEvent<HTMLDivElement>) {
    if (!dragPanRef.current) return;
    const dx = e.clientX - dragPanRef.current.startX;
    const dy = e.clientY - dragPanRef.current.startY;
    setPan({ x: dragPanRef.current.origX + dx, y: dragPanRef.current.origY + dy });
  }

  function handleCanvasMouseUp() {
    dragPanRef.current = null;
  }

  const toolsList = graph.tools ?? [];
  const relatedEdges = useMemo(
    () => (selectedNode ? graph.edges.filter(e => e.source === selectedNode.id || e.target === selectedNode.id) : []),
    [graph.edges, selectedNode],
  );

  // Compute bounding box for minimap
  const bounds = useMemo(() => {
    if (graph.nodes.length === 0) return { minX: 0, minY: 0, maxX: 600, maxY: 400 };
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const n of graph.nodes) {
      minX = Math.min(minX, n.position.x);
      minY = Math.min(minY, n.position.y);
      maxX = Math.max(maxX, n.position.x + NODE_W);
      maxY = Math.max(maxY, n.position.y + NODE_H);
    }
    return { minX: minX - 20, minY: minY - 20, maxX: maxX + 20, maxY: maxY + 20 };
  }, [graph.nodes]);

  const systemLines = (systemNode?.text ?? "").split("\n");

  return (
    <div className="rounded-2xl border border-cedar-border bg-cedar-surface overflow-hidden shadow-xs">
      {/* Top Toolbar (matching Fig 2) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator bg-cedar-surface-subtle px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant={showSystemPrompt ? "primary" : "secondary"}
            onPress={() => setShowSystemPrompt(v => !v)}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            System Prompt
          </Button>
          <Button
            size="sm"
            variant={showToolsCard ? "primary" : "secondary"}
            onPress={() => setShowToolsCard(v => !v)}
          >
            <Wrench className="h-3.5 w-3.5" />
            LLM Tool ({toolsList.length})
            {unregisteredToolNames.length > 0 && (
              <span className="ml-1 rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                !{unregisteredToolNames.length}
              </span>
            )}
          </Button>
          {!readOnly && (
            <>
              <Button size="sm" variant="secondary" isDisabled={!selectedNode} onPress={() => handleAddNode("next")}>
                <Plus className="h-3.5 w-3.5" />
                {isZh ? "追加下一轮" : "Add Turn"}
              </Button>
              <Button size="sm" variant="secondary" isDisabled={!selectedNode} onPress={() => handleAddNode("lateral")}>
                <GitBranch className="h-3.5 w-3.5" />
                {isZh ? "横向分支" : "Add Branch"}
              </Button>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Chip size="sm" variant="soft">
            Assistant: {assistantCount} / {graph.nodes.length}
          </Chip>
          <Chip size="sm" variant="soft" color="accent">
            Branch {branchCount}
          </Chip>
          {!readOnly && (
            <div className="flex items-center gap-1">
              <Button isIconOnly size="sm" variant="ghost" isDisabled={history.length === 0} onPress={handleUndo} aria-label="Undo">
                <Undo2 className="h-3.5 w-3.5" />
              </Button>
              <Button isIconOnly size="sm" variant="ghost" isDisabled={future.length === 0} onPress={handleRedo} aria-label="Redo">
                <Redo2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          )}
          <Button size="sm" variant={showEditPanel ? "secondary" : "ghost"} onPress={() => setShowEditPanel(v => !v)}>
            {isZh ? "编辑面板" : "Edit Panel"}
          </Button>
        </div>
      </div>

      {/* Interactive Workspace Area */}
      <div className="relative flex min-h-[600px] overflow-hidden bg-cedar-bg">
        {/* Pannable & Zoomable Graph Canvas */}
        <div
          onMouseDown={handleCanvasMouseDown}
          onMouseMove={handleCanvasMouseMove}
          onMouseUp={handleCanvasMouseUp}
          onMouseLeave={handleCanvasMouseUp}
          className="relative flex-1 overflow-hidden cursor-grab active:cursor-grabbing select-none"
          style={{
            backgroundImage: "radial-gradient(circle, var(--cedar-field-border) 1px, transparent 1px)",
            backgroundSize: "20px 20px",
          }}
        >
          {/* Graph Transform Layer */}
          <div
            style={{
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transformOrigin: "0 0",
            }}
            className="absolute inset-0"
          >
            {/* Edges SVG */}
            <svg className="pointer-events-none overflow-visible" width="1" height="1">
              {graph.edges.map(edge => {
                const src = nodeById.get(edge.source);
                const tgt = nodeById.get(edge.target);
                if (!src || !tgt) return null;
                const isLateral = edge.kind === "lateral";
                const x1 = isLateral ? src.position.x + NODE_W : src.position.x + NODE_W / 2;
                const y1 = isLateral ? src.position.y + NODE_H / 2 : src.position.y + NODE_H;
                const x2 = isLateral ? tgt.position.x : tgt.position.x + NODE_W / 2;
                const y2 = isLateral ? tgt.position.y + NODE_H / 2 : tgt.position.y;
                const midX = (x1 + x2) / 2;
                const midY = (y1 + y2) / 2;
                const d = isLateral
                  ? `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`
                  : `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
                return (
                  <g key={edge.id}>
                    <path
                      d={d}
                      fill="none"
                      stroke={isLateral ? "var(--cedar-accent)" : "var(--cedar-primary)"}
                      strokeWidth={2}
                      strokeDasharray={isLateral ? "5 4" : undefined}
                      opacity={0.75}
                    />
                    <circle
                      cx={x2}
                      cy={y2}
                      r={3.5}
                      fill={isLateral ? "var(--cedar-accent)" : "var(--cedar-primary)"}
                    />
                  </g>
                );
              })}
            </svg>

            {/* Interactive Node Cards */}
            {graph.nodes.map((node, idx) => {
              const isSelected = node.id === selectedNode?.id;
              const style = ROLE_STYLES[node.role];
              const isExcludedFromLoss = node.weight === 0;
              return (
                <div
                  key={node.id}
                  data-dialogue-interactive="true"
                  onClick={() => {
                    setSelectedNodeId(node.id);
                    setShowEditPanel(true);
                  }}
                  style={{
                    left: node.position.x,
                    top: node.position.y,
                    width: NODE_W,
                    minHeight: NODE_H,
                  }}
                  className={`absolute rounded-xl border bg-cedar-surface p-2.5 shadow-xs transition-all cursor-pointer ${
                    isSelected
                      ? "border-cedar-primary ring-2 ring-cedar-primary/20 shadow-md"
                      : "border-cedar-border hover:border-cedar-field-border-hover"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span
                      className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${style.bg} ${style.text} ${style.border}`}
                    >
                      {style.label}
                    </span>
                    <div className="flex items-center gap-1 text-[10px] text-cedar-subtle font-mono">
                      {isExcludedFromLoss && (
                        <span className="rounded bg-amber-100 px-1 text-[9px] font-sans font-semibold text-amber-800">
                          no-loss
                        </span>
                      )}
                      <span>#{idx + 1}</span>
                    </div>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-[11px] leading-4 text-cedar-ink">
                    {(node.text ?? "").trim() || (
                      <span className="italic text-cedar-subtle">
                        {isZh ? "(空消息)" : "(empty message)"}
                      </span>
                    )}
                  </p>
                  {node.tool_calls && node.tool_calls.length > 0 && (
                    <div className="mt-1 text-[10px] font-medium text-cedar-primary">
                      🔧 {node.tool_calls.length} tool call(s)
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Floating System Prompt Card (Top-Left, matching Fig 2) */}
          {showSystemPrompt && (
            <div
              data-dialogue-interactive="true"
              className="absolute left-3 top-3 z-20 w-[340px] max-w-[calc(100%-24px)] rounded-2xl border border-cedar-border bg-cedar-surface/95 backdrop-blur-xs shadow-lg"
            >
              <div className="flex items-center justify-between border-b border-cedar-separator px-3.5 py-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-cedar-ink">
                  <MessageSquare className="h-3.5 w-3.5 text-cedar-primary" />
                  <span>System Prompt</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setShowLineNumbers(v => !v)}
                    className="text-[10px] text-cedar-muted hover:text-cedar-ink"
                  >
                    {showLineNumbers ? "Hide #" : "Line #"}
                  </button>
                  <Button isIconOnly size="sm" variant="ghost" onPress={() => setShowSystemPrompt(false)} aria-label="Close">
                    <X className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
              <div className="p-3">
                {systemNode ? (
                  <div className="flex gap-2">
                    {showLineNumbers && (
                      <div className="select-none pt-2 text-right font-mono text-[11px] leading-5 text-cedar-subtle">
                        {systemLines.map((_, i) => (
                          <div key={i}>{i + 1}</div>
                        ))}
                      </div>
                    )}
                    <TextArea
                      rows={5}
                      readOnly={readOnly}
                      value={systemNode.text ?? ""}
                      onChange={e =>
                        !readOnly && updateNode(systemNode.id, n => ({ ...n, text: e.target.value }), false)
                      }
                      className="w-full font-mono text-xs leading-5"
                      placeholder={isZh ? "输入系统提示词..." : "Enter system prompt..."}
                    />
                  </div>
                ) : (
                  <div className="py-3 text-center text-xs text-cedar-subtle">
                    {isZh ? "当前对话图不包含 System 节点" : "No system node in this dialogue graph"}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Floating LLM Tool Card (Top-Right inside canvas, matching Fig 2) */}
          {showToolsCard && (
            <div
              data-dialogue-interactive="true"
              className="absolute right-3 top-3 z-20 w-56 rounded-2xl border border-cedar-border bg-cedar-surface/95 backdrop-blur-xs shadow-lg"
            >
              <div className="flex items-center justify-between border-b border-cedar-separator px-3 py-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-cedar-ink">
                  <Wrench className="h-3.5 w-3.5 text-amber-600" />
                  <span>LLM Tool</span>
                </div>
                <Button isIconOnly size="sm" variant="ghost" onPress={() => setShowToolsCard(false)} aria-label="Close">
                  <X className="h-3.5 w-3.5" />
                </Button>
              </div>
              <div className="p-2.5 space-y-2">
                {toolsList.length === 0 ? (
                  <div className="py-1 text-center text-[11px] text-cedar-subtle">
                    {isZh ? "暂无工具定义" : "No tools registered"}
                  </div>
                ) : (
                  <div className="space-y-1 max-h-36 overflow-y-auto">
                    {toolsList.map((tool, i) => {
                      const fn = tool.function as { name?: string } | undefined;
                      const toolName = fn?.name ?? String(tool.name ?? `tool_${i + 1}`);
                      return (
                        <div
                          key={`${toolName}-${i}`}
                          className="flex items-center justify-between rounded-lg bg-cedar-bg px-2.5 py-1.5 text-xs"
                        >
                          <span className="truncate font-mono text-[11px] font-medium text-cedar-ink">
                            {toolName}
                          </span>
                          {!readOnly && (
                            <button
                              type="button"
                              onClick={() => handleRemoveTool(i)}
                              className="text-cedar-subtle hover:text-red-500"
                              aria-label="Remove tool"
                            >
                              <X className="h-3 w-3" />
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
                {unregisteredToolNames.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/90 p-2 space-y-1.5">
                    <div className="text-[10px] font-semibold text-amber-800">
                      {isZh
                        ? `检测到 ${unregisteredToolNames.length} 个未注册工具调用`
                        : `${unregisteredToolNames.length} unregistered tool(s) used`}
                    </div>
                    {unregisteredToolNames.map(name => (
                      <div key={name} className="flex items-center justify-between gap-2 text-[11px]">
                        <span className="truncate font-mono text-amber-900">{name}</span>
                        {!readOnly && (
                          <button
                            type="button"
                            onClick={() => registerToolName(name)}
                            className="shrink-0 rounded bg-amber-600 px-1.5 py-0.5 text-[10px] font-semibold text-white hover:bg-amber-700"
                          >
                            {isZh ? "+ 注册" : "+ Register"}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
                {!readOnly && (
                  <div className="flex items-center gap-1">
                    <Input
                      value={newToolName}
                      onChange={e => setNewToolName(e.target.value)}
                      placeholder={isZh ? "工具名..." : "Tool name..."}
                      className="w-full text-xs"
                    />
                    <Button isIconOnly size="sm" variant="primary" isDisabled={!newToolName.trim()} onPress={handleAddTool} aria-label="Add tool">
                      <Plus className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Bottom-Left Minimap + Zoom Controls (matching Fig 2) */}
          <div
            data-dialogue-interactive="true"
            className="absolute bottom-3 left-3 z-20 flex items-end gap-2"
          >
            <div className="hidden sm:block rounded-xl border border-cedar-border bg-cedar-surface/95 p-2 shadow-sm">
              <svg
                width={120}
                height={72}
                viewBox={`${bounds.minX} ${bounds.minY} ${Math.max(100, bounds.maxX - bounds.minX)} ${Math.max(80, bounds.maxY - bounds.minY)}`}
              >
                {graph.nodes.map(n => (
                  <rect
                    key={n.id}
                    x={n.position.x}
                    y={n.position.y}
                    width={NODE_W}
                    height={NODE_H}
                    rx={12}
                    fill={n.id === selectedNode?.id ? "var(--cedar-primary)" : "var(--cedar-field-border)"}
                  />
                ))}
              </svg>
            </div>
            <div className="flex items-center gap-1 rounded-xl border border-cedar-border bg-cedar-surface/95 px-2 py-1 shadow-sm">
              <Button isIconOnly size="sm" variant="ghost" onPress={() => setZoom(z => Math.max(0.4, Number((z - 0.1).toFixed(2))))} aria-label="Zoom out">
                <ZoomOut className="h-3.5 w-3.5" />
              </Button>
              <span className="w-10 text-center font-mono text-[11px] font-medium text-cedar-ink">
                {Math.round(zoom * 100)}%
              </span>
              <Button isIconOnly size="sm" variant="ghost" onPress={() => setZoom(z => Math.min(1.8, Number((z + 0.1).toFixed(2))))} aria-label="Zoom in">
                <ZoomIn className="h-3.5 w-3.5" />
              </Button>
              <Button isIconOnly size="sm" variant="ghost" onPress={() => { setZoom(1); setPan({ x: 40, y: 32 }); }} aria-label="Reset view">
                <Maximize2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </div>

        {/* Right Drawer: Edit Panel (matching Fig 2) */}
        {showEditPanel && selectedNode && (
          <aside className="w-full sm:w-[330px] shrink-0 border-l border-cedar-border bg-cedar-surface flex flex-col">
            <div className="flex items-center justify-between border-b border-cedar-separator px-4 py-3 bg-cedar-surface-subtle">
              <div className="flex items-center gap-2 min-w-0">
                <span className="text-xs font-bold text-cedar-ink">Edit Panel</span>
                <span className="truncate rounded-md bg-cedar-surface-muted px-1.5 py-0.5 font-mono text-[10px] text-cedar-muted">
                  {selectedNode.id}
                </span>
              </div>
              <div className="flex items-center gap-1">
                {!readOnly && graph.nodes.length > 1 && (
                  <Button isIconOnly size="sm" variant="ghost" onPress={handleDeleteSelectedNode} aria-label="Delete node">
                    <Trash2 className="h-3.5 w-3.5 text-red-500" />
                  </Button>
                )}
                <Button isIconOnly size="sm" variant="ghost" onPress={() => setShowEditPanel(false)} aria-label="Close panel">
                  <X className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {/* Role & Round */}
              <div className="grid grid-cols-2 gap-2.5 items-end">
                <div className="space-y-1">
                  <label className="text-[11px] font-semibold text-cedar-muted">Role</label>
                  <CedarSelect
                    size="sm"
                    className="w-full"
                    disabled={readOnly}
                    value={selectedNode.role}
                    onChange={val => updateNode(selectedNode.id, n => ({ ...n, role: val as DialogueRole }))}
                    options={[
                      { value: "system", label: "system" },
                      { value: "user", label: "user" },
                      { value: "assistant", label: "assistant" },
                      { value: "tool", label: "tool" },
                    ]}
                  />
                </div>
                <div className="flex items-center justify-between rounded-xl border border-cedar-separator bg-cedar-bg px-3 py-1.5 text-xs">
                  <span className="text-cedar-muted">Round</span>
                  <Chip size="sm" variant="soft" color="accent">
                    {selectedIndex + 1}
                  </Chip>
                </div>
              </div>

              {/* Content: Structured Form UI for tool nodes; rich text with IME support for others */}
              {selectedNode.role === "tool" ? (
                <div className="space-y-3">
                  <div className="space-y-1">
                    <label className="text-[11px] font-semibold text-cedar-muted">
                      {isZh ? "关联调用 ID (tool_call_id)" : "Tool Call ID"}
                    </label>
                    <Input
                      readOnly={readOnly}
                      value={selectedNode.tool_call_id ?? ""}
                      onChange={e => {
                        if (readOnly) return;
                        const val = e.target.value;
                        updateNode(selectedNode.id, n => ({ ...n, tool_call_id: val || undefined }));
                      }}
                      placeholder="call_001"
                      className="w-full font-mono text-xs"
                    />
                  </div>
                  <StructuredJsonFieldsEditor
                    value={selectedNode.text ?? ""}
                    onChange={nextJson => updateNode(selectedNode.id, n => ({ ...n, text: nextJson }))}
                    locale={locale}
                    readOnly={readOnly}
                    label={isZh ? "工具返回结果（结构化字段）" : "Tool Result Fields"}
                    emptyHint={isZh ? "暂无返回字段，点击下方添加" : "No result fields yet"}
                  />
                </div>
              ) : (
                <div className="space-y-1.5">
                  <label className="text-[11px] font-semibold text-cedar-muted">Content</label>
                  <TextArea
                    rows={5}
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
                      updateNode(selectedNode.id, n => ({ ...n, text: val }), !composing);
                    }}
                    className="w-full text-xs"
                    placeholder={isZh ? "输入节点消息文本..." : "Enter message content..."}
                  />
                </div>
              )}

              {/* Assistant Tool Calls: structured dropdown + key-value arguments */}
              {selectedNode.role === "assistant" && (
                <div className="rounded-xl border border-cedar-separator bg-cedar-surface-subtle p-3 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold text-cedar-muted">
                      <Wrench className="h-3.5 w-3.5 text-amber-600" />
                      <span>
                        {isZh
                          ? `工具调用 (${(selectedNode.tool_calls ?? []).length})`
                          : `Tool Calls (${(selectedNode.tool_calls ?? []).length})`}
                      </span>
                    </div>
                    {!readOnly && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onPress={() => {
                          const defaultName = Array.from(registeredToolNames)[0] ?? "";
                          const curCalls = selectedNode.tool_calls ?? [];
                          const nextCall = {
                            id: `call_${Date.now().toString(36).slice(-4)}`,
                            name: defaultName,
                            arguments: "{}",
                          };
                          updateNode(selectedNode.id, n => ({
                            ...n,
                            tool_calls: [...curCalls, nextCall],
                          }));
                        }}
                      >
                        <Plus className="h-3 w-3" />
                        {isZh ? "添加调用" : "Add Call"}
                      </Button>
                    )}
                  </div>

                  {(selectedNode.tool_calls ?? []).length === 0 ? (
                    <div className="py-1 text-center text-[11px] text-cedar-subtle">
                      {isZh ? "该节点未调用工具" : "No tool calls on this turn"}
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {(selectedNode.tool_calls ?? []).map((rawTc, idx) => {
                        const tc = rawTc as {
                          id?: string;
                          type?: string;
                          name?: string;
                          arguments?: string | Record<string, unknown>;
                          function?: { name?: string; arguments?: string | Record<string, unknown> };
                        };
                        const isOpenAiShape = Boolean(tc.function);
                        const tcName = (tc.function?.name ?? tc.name ?? "").trim();
                        const rawArgs = tc.function?.arguments ?? tc.arguments ?? "{}";
                        const argsStr = typeof rawArgs === "string" ? rawArgs : JSON.stringify(rawArgs);
                        const toolOptions = Array.from(
                          new Set([...Array.from(registeredToolNames), ...(tcName ? [tcName] : [])]),
                        ).map(name => ({
                          value: name,
                          label: registeredToolNames.has(name)
                            ? name
                            : isZh
                              ? `${name}（未注册）`
                              : `${name} (unregistered)`,
                        }));

                        function updateToolCall(nextName: string, nextArgsJson: string) {
                          updateNode(selectedNode.id, n => {
                            const nextList = [...(n.tool_calls ?? [])];
                            const prev = nextList[idx] ?? {};
                            nextList[idx] = isOpenAiShape
                              ? {
                                  ...prev,
                                  type: "function",
                                  function: { name: nextName, arguments: nextArgsJson },
                                }
                              : {
                                  ...prev,
                                  id: tc.id ?? `call_${idx + 1}`,
                                  name: nextName,
                                  arguments: nextArgsJson,
                                };
                            return { ...n, tool_calls: nextList };
                          });
                        }

                        return (
                          <div
                            key={`${tc.id ?? idx}-${idx}`}
                            className="rounded-lg border border-cedar-border bg-white p-2.5 space-y-2"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="min-w-0 flex-1">
                                {toolOptions.length > 0 ? (
                                  <CedarSelect
                                    size="sm"
                                    className="w-full"
                                    disabled={readOnly}
                                    value={tcName}
                                    placeholder={isZh ? "选择已注册工具..." : "Select registered tool..."}
                                    onChange={val => updateToolCall(val, argsStr)}
                                    options={toolOptions}
                                  />
                                ) : (
                                  <div className="text-[11px] text-amber-700">
                                    {isZh ? "请先在上方 LLM Tool 注册工具" : "Register a tool in LLM Tool first"}
                                  </div>
                                )}
                              </div>
                              {!readOnly && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    updateNode(selectedNode.id, n => ({
                                      ...n,
                                      tool_calls: (n.tool_calls ?? []).filter((_, i) => i !== idx),
                                    }))
                                  }
                                  className="rounded p-1 text-cedar-subtle hover:bg-red-50 hover:text-red-500 transition-colors"
                                  title={isZh ? "移除工具调用" : "Remove tool call"}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              )}
                            </div>

                            <StructuredJsonFieldsEditor
                              value={argsStr}
                              onChange={nextArgs => updateToolCall(tcName, nextArgs)}
                              locale={locale}
                              readOnly={readOnly}
                              compact
                              label={isZh ? "调用参数" : "Arguments"}
                              emptyHint={isZh ? "无参数，可点击下方添加" : "No arguments"}
                            />
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* Loss Toggle (matching Fig 2: "This response is not used for learning.") */}
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-3 space-y-1.5">
                <div className="text-[11px] font-semibold text-cedar-muted">Loss</div>
                <label className="flex items-center gap-2 text-xs text-cedar-ink cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={selectedNode.weight === 0}
                    onChange={e =>
                      updateNode(selectedNode.id, n => ({ ...n, weight: e.target.checked ? 0 : 1 }))
                    }
                    className="h-3.5 w-3.5 accent-indigo-600 rounded"
                  />
                  <span>
                    {isZh ? "此回复不参与训练计算（weight = 0）" : "This response is not used for learning."}
                  </span>
                </label>
              </div>

              {/* Branch / Edge Ordering */}
              {relatedEdges.length > 0 && (
                <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-surface-subtle p-3">
                  <div className="text-[11px] font-semibold text-cedar-muted">
                    {isZh ? "关联连线与分支顺序" : "Connected Edges & Branch Order"}
                  </div>
                  {relatedEdges.map(edge => (
                    <div
                      key={edge.id}
                      className="flex items-center justify-between gap-2 rounded-lg bg-cedar-surface px-2.5 py-1.5 text-[11px] border border-cedar-separator"
                    >
                      <span className="font-mono truncate text-cedar-ink">
                        {edge.source} → {edge.target} ({edge.kind})
                      </span>
                      {!readOnly && (
                        <Input
                          type="number"
                          min={0}
                          value={String(edge.order)}
                          onChange={e => {
                            const nextOrder = Number.parseInt(e.target.value, 10) || 0;
                            updateEdge(edge.id, cur => ({ ...cur, order: nextOrder }));
                          }}
                          className="w-14 text-xs"
                        />
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Validation Issues */}
              <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-3 space-y-1.5">
                <div className="text-[11px] font-semibold text-cedar-muted">Issues</div>
                {validationIssues.length === 0 ? (
                  <div className="flex items-center gap-1.5 text-xs text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>{isZh ? "无校验异常" : "No validation issues"}</span>
                  </div>
                ) : (
                  <ul className="space-y-1">
                    {validationIssues.map((msg, i) => (
                      <li key={i} className="flex items-start gap-1.5 text-xs text-amber-700">
                        <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                        <span>{msg}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            {/* Footer: Previous / Next Node navigation (matching Fig 2) */}
            <div className="flex items-center justify-between gap-2 border-t border-cedar-separator bg-cedar-surface-subtle px-4 py-2.5">
              <Button
                size="sm"
                variant="secondary"
                isDisabled={selectedIndex <= 0}
                onPress={() => {
                  const prev = graph.nodes[selectedIndex - 1];
                  if (prev) setSelectedNodeId(prev.id);
                }}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                {isZh ? "上一节点" : "Previous Node"}
              </Button>
              <Button
                size="sm"
                variant="primary"
                isDisabled={selectedIndex >= graph.nodes.length - 1}
                onPress={() => {
                  const next = graph.nodes[selectedIndex + 1];
                  if (next) setSelectedNodeId(next.id);
                }}
              >
                {isZh ? "下一节点" : "Next Node"}
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
