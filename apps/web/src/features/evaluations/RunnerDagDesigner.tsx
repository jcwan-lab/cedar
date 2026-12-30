import { useLocalLinks } from "../navigator/PageState";
import { useMemo, useState } from "react";
import { Button, Chip, Input } from "@heroui/react";
import {
  ArrowLeft,
  CheckCircle2,
  Copy,
  Cpu,
  GitBranch,
  GitFork,
  Layers,
  Plus,
  Rocket,
  Save,
  Sliders,
  Trash2,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import {
  createRunnerVersionApi,
  publishRunnerVersionApi,
  updateRunnerVersionApi,
} from "../../core/api/evaluation";
import type { Locale } from "../../core/enums";
import type { ModelSummary, RunnerSummary, RunnerVersionSummary } from "../../core/types/evaluation";
import type { TemplateItem } from "../../core/types/templates";

export interface DagNodeDef {
  id: string;
  name: string;
  image: string;
  command: string;
  dependencies: string[]; // upstream node ids
}

interface ParamFieldRow {
  name: string;
  type: "string" | "number" | "integer" | "boolean";
  enumValues: string;
}

export interface RunnerDagDesignerProps {
  workspaceId: string;
  locale: Locale;
  runner: RunnerSummary;
  sourceVersion: RunnerVersionSummary | null;
  mode: "create" | "edit_draft" | "view_published";
  models?: ModelSummary[];
  templates: TemplateItem[];
  onBack: () => void;
  onSaved: () => Promise<void>;
  onSwitchToClone?: () => void;
}

const DEFAULT_PINNED_IMAGE = `registry.example.com/cedar/asr-eval@sha256:${"a".repeat(64)}`;

function sanitizeStepName(raw: string): string {
  const cleaned = raw
    .toLowerCase()
    .replace(/[^a-z0-9-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return cleaned || "step";
}

function parseSpecToNodes(spec: Record<string, unknown> | undefined): DagNodeDef[] {
  const inner = (spec?.spec ?? {}) as Record<string, unknown>;
  const templates = (Array.isArray(inner.templates) ? inner.templates : []) as Array<Record<string, unknown>>;
  const containerByName = new Map<string, { image: string; command: string }>();
  const containerOrder: string[] = [];

  for (const t of templates) {
    const tName = typeof t.name === "string" ? t.name : "";
    const container = t.container as Record<string, unknown> | undefined;
    if (tName && container && typeof container === "object") {
      const img = typeof container.image === "string" && container.image ? container.image : DEFAULT_PINNED_IMAGE;
      const cmd = Array.isArray(container.command) ? container.command.map(String).join(" ") : "python -m run";
      containerByName.set(tName, { image: img, command: cmd });
      containerOrder.push(tName);
    }
  }

  const dagTpl = templates.find(t => t.dag && typeof t.dag === "object");
  const dagTasks = ((dagTpl?.dag as Record<string, unknown> | undefined)?.tasks ?? []) as Array<
    Record<string, unknown>
  >;

  if (dagTasks.length > 0) {
    const idByTaskName = new Map<string, string>();
    dagTasks.forEach((task, idx) => {
      const nm = String(task.name ?? `step-${idx + 1}`);
      idByTaskName.set(nm, `n_${idx + 1}`);
    });
    return dagTasks.map((task, idx) => {
      const nm = String(task.name ?? `step-${idx + 1}`);
      const tplRef = String(task.template ?? nm);
      const c = containerByName.get(tplRef) ?? { image: DEFAULT_PINNED_IMAGE, command: `python -m ${nm}` };
      const depsRaw = Array.isArray(task.dependencies) ? task.dependencies.map(String) : [];
      const deps = depsRaw.map(d => idByTaskName.get(d)).filter((x): x is string => Boolean(x));
      return { id: `n_${idx + 1}`, name: nm, image: c.image, command: c.command, dependencies: deps };
    });
  }

  if (containerOrder.length > 0) {
    return containerOrder.map((nm, idx) => {
      const c = containerByName.get(nm)!;
      return {
        id: `n_${idx + 1}`,
        name: nm,
        image: c.image,
        command: c.command,
        dependencies: idx === 0 ? [] : [`n_${idx}`],
      };
    });
  }

  // Default 4-node fan-out / fan-in DAG so users immediately see branching capability
  return [
    { id: "n_1", name: "prepare", image: DEFAULT_PINNED_IMAGE, command: "python -m prepare", dependencies: [] },
    { id: "n_2", name: "predict-a", image: DEFAULT_PINNED_IMAGE, command: "python -m predict --branch a", dependencies: ["n_1"] },
    { id: "n_3", name: "predict-b", image: DEFAULT_PINNED_IMAGE, command: "python -m predict --branch b", dependencies: ["n_1"] },
    { id: "n_4", name: "score", image: DEFAULT_PINNED_IMAGE, command: "python -m score", dependencies: ["n_2", "n_3"] },
  ];
}

function parseSchemaParams(schema: Record<string, unknown> | undefined): ParamFieldRow[] {
  const props = (schema?.properties ?? {}) as Record<string, { type?: string; enum?: string[] }>;
  return Object.entries(props).map(([name, def]) => ({
    name,
    type: (def.type as ParamFieldRow["type"]) || "string",
    enumValues: Array.isArray(def.enum) ? def.enum.join(",") : "",
  }));
}

function wouldCreateCycle(nodes: DagNodeDef[], targetId: string, candidateDepId: string): boolean {
  if (targetId === candidateDepId) return true;
  const byId = new Map(nodes.map(n => [n.id, n]));
  const visited = new Set<string>();
  const stack = [candidateDepId];
  while (stack.length > 0) {
    const curr = stack.pop()!;
    if (curr === targetId) return true;
    if (visited.has(curr)) continue;
    visited.add(curr);
    const node = byId.get(curr);
    if (node) {
      for (const d of node.dependencies) stack.push(d);
    }
  }
  return false;
}

function computeLayeredLayout(nodes: DagNodeDef[]) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const depthMemo = new Map<string, number>();

  function getDepth(id: string, trail = new Set<string>()): number {
    if (depthMemo.has(id)) return depthMemo.get(id)!;
    if (trail.has(id)) return 0;
    trail.add(id);
    const node = byId.get(id);
    if (!node || node.dependencies.length === 0) {
      depthMemo.set(id, 0);
      return 0;
    }
    const d = 1 + Math.max(...node.dependencies.map(dep => getDepth(dep, new Set(trail))));
    depthMemo.set(id, d);
    return d;
  }

  const columns = new Map<number, DagNodeDef[]>();
  for (const n of nodes) {
    const col = getDepth(n.id);
    const list = columns.get(col) ?? [];
    list.push(n);
    columns.set(col, list);
  }

  const NODE_W = 216;
  const NODE_H = 104;
  const COL_GAP = 84;
  const ROW_GAP = 28;
  const PAD_X = 32;
  const PAD_Y = 32;

  const colCount = Math.max(1, ...Array.from(columns.keys()).map(k => k + 1));
  const maxRows = Math.max(1, ...Array.from(columns.values()).map(list => list.length));
  const canvasW = Math.max(680, PAD_X * 2 + colCount * NODE_W + (colCount - 1) * COL_GAP);
  const canvasH = Math.max(340, PAD_Y * 2 + maxRows * NODE_H + (maxRows - 1) * ROW_GAP);

  const posById = new Map<string, { x: number; y: number }>();
  for (const [colIdx, list] of columns.entries()) {
    const colHeight = list.length * NODE_H + (list.length - 1) * ROW_GAP;
    const startY = Math.max(PAD_Y, Math.round((canvasH - colHeight) / 2));
    const x = PAD_X + colIdx * (NODE_W + COL_GAP);
    list.forEach((n, rowIdx) => {
      posById.set(n.id, { x, y: startY + rowIdx * (NODE_H + ROW_GAP) });
    });
  }

  return { posById, canvasW, canvasH, NODE_W, NODE_H };
}

export function RunnerDagDesigner({
  workspaceId,
  locale,
  runner,
  sourceVersion,
  mode,
  models = [],
  templates,
  onBack,
  onSaved,
  onSwitchToClone,
}: RunnerDagDesignerProps) {
  const isZh = locale === "zh-CN";
  const readOnly = mode === "view_published";

  const [nodes, setNodes] = useState<DagNodeDef[]>(() => parseSpecToNodes(sourceVersion?.workflow_template_spec));
  const [selectedId, setSelectedId] = useState<string>(() => parseSpecToNodes(sourceVersion?.workflow_template_spec)[0]?.id ?? "");

  const [templateId, setTemplateId] = useState<string>(() => sourceVersion?.template_id ?? templates[0]?.id ?? "");
  const [boundModelId, setBoundModelId] = useState<string>(() => sourceVersion?.bound_model_id ?? "");
  const [compatibleVersions, setCompatibleVersions] = useState<number[]>(() =>
    sourceVersion?.compatible_template_versions ? [...sourceVersion.compatible_template_versions] : [],
  );
  const [namespace, setNamespace] = useState<string>(() => sourceVersion?.namespace || "cedar-eval");
  const [wftName, setWftName] = useState<string>(() => {
    if (sourceVersion) {
      return mode === "create"
        ? `${sourceVersion.workflow_template_name.replace(/-v\d+$/, "")}-v${runner.versions.length + 1}`
        : sourceVersion.workflow_template_name;
    }
    const slug = sanitizeStepName(runner.name);
    return `${slug}-v${runner.versions.length + 1}`;
  });
  const [cpuPreset, setCpuPreset] = useState<string>(() => String(sourceVersion?.resource_preset?.cpu ?? "2"));
  const [memPreset, setMemPreset] = useState<string>(() => String(sourceVersion?.resource_preset?.memory ?? "4Gi"));
  const [gpuPreset, setGpuPreset] = useState<string>(() => String(sourceVersion?.resource_preset?.gpu ?? "0"));
  const [paramRows, setParamRows] = useState<ParamFieldRow[]>(() =>
    sourceVersion ? parseSchemaParams(sourceVersion.input_schema) : [{ name: "language", type: "string", enumValues: "zh,en" }],
  );
  const [showParams, setShowParams] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selectedNode = useMemo(() => nodes.find(n => n.id === selectedId) ?? nodes[0] ?? null, [nodes, selectedId]);
  useLocalLinks(useMemo(() => [{
    label: isZh ? "检查依赖" : "Check dependencies",
    visit: () => {
      const unresolved = new Map(nodes.map(n => [n.id, new Set(n.dependencies)]));
      const ready = nodes.filter(n => !n.dependencies.length).map(n => n.id);
      while (ready.length) {
        const id = ready.pop()!;
        unresolved.delete(id);
        unresolved.forEach((deps, key) => {
          if (deps.delete(id) && !deps.size) ready.push(key);
        });
      }
      const repeated = nodes.length - new Set(nodes.map(n => sanitizeStepName(n.name))).size;
      setNotice(isZh
        ? `画布共 ${nodes.length} 个节点，${unresolved.size} 个节点依赖缺失或受循环影响，${repeated} 个节点重名。`
        : `${nodes.length} nodes, ${unresolved.size} blocked by missing or cyclic dependencies, ${repeated} duplicate names.`);
    },
  }, {
    label: isZh ? "兼容模板" : "Compatible template",
    visit: () => {
      const tpl = templates.find(t => t.id === templateId);
      const versions = compatibleVersions.map(v => "v" + v).join(", ") || (isZh ? "全部版本" : "All versions");
      setNotice(tpl ? tpl.name + " · " + versions : isZh ? "请选择模板。" : "Select a template.");
    },
  }, ...(sourceVersion ? [{
    label: isZh ? "版本差异" : "Version changes",
    visit: () => {
      const original = parseSpecToNodes(sourceVersion.workflow_template_spec);
      const snapshot = (items: DagNodeDef[]) => {
        const names = new Map(items.map(item => [item.id, item.name]));
        return new Map(items.map(item => [item.name, JSON.stringify([
          item.image, item.command, item.dependencies.map(id => names.get(id)).sort(),
        ])]));
      };
      const before = snapshot(original);
      const after = snapshot(nodes);
      if (after.size !== nodes.length || before.size !== original.length) {
        setNotice(isZh ? "存在重名节点，无法按名称对比。" : "Duplicate node names prevent comparison.");
        return;
      }
      const added = nodes.filter(n => !before.has(n.name)).length;
      const removed = original.filter(n => !after.has(n.name)).length;
      const changed = nodes.filter(n => before.has(n.name) && before.get(n.name) !== after.get(n.name)).length;
      setNotice(isZh
        ? `与 v${sourceVersion.version} 对比，节点新增 ${added}、移除 ${removed}、镜像、命令或依赖变化 ${changed}。`
        : `Compared with v${sourceVersion.version}: ${added} added, ${removed} removed, ${changed} with changed image, command or dependencies.`);
    },
  }] : [])], [isZh, nodes, sourceVersion, templates, templateId, compatibleVersions]));
  const layout = useMemo(() => computeLayeredLayout(nodes), [nodes]);

  const edges = useMemo(() => {
    const list: Array<{ from: string; to: string }> = [];
    for (const n of nodes) {
      for (const dep of n.dependencies) {
        if (layout.posById.has(dep) && layout.posById.has(n.id)) {
          list.push({ from: dep, to: n.id });
        }
      }
    }
    return list;
  }, [nodes, layout.posById]);

  function nextNodeId(): string {
    let idx = nodes.length + 1;
    while (nodes.some(n => n.id === `n_${idx}`)) idx += 1;
    return `n_${idx}`;
  }

  function nextUniqueName(base: string): string {
    const clean = sanitizeStepName(base);
    if (!nodes.some(n => n.name === clean)) return clean;
    const suffixes = ["a", "b", "c", "d", "e", "f"];
    for (const s of suffixes) {
      if (!nodes.some(n => n.name === `${clean}-${s}`)) return `${clean}-${s}`;
    }
    return `${clean}-${nodes.length + 1}`;
  }

  function handleAddBranch(parentId: string | null) {
    if (readOnly) return;
    const parent = parentId ? nodes.find(n => n.id === parentId) : null;
    const id = nextNodeId();
    const name = nextUniqueName(parent ? `${parent.name}-branch` : "step");
    const newNode: DagNodeDef = {
      id,
      name,
      image: parent?.image || DEFAULT_PINNED_IMAGE,
      command: `python -m ${name.replace(/-/g, "_")}`,
      dependencies: parent ? [parent.id] : [],
    };
    setNodes(prev => [...prev, newNode]);
    setSelectedId(id);
  }

  function handleLoadFanOutPreset() {
    if (readOnly) return;
    const preset: DagNodeDef[] = [
      { id: "n_1", name: "prepare", image: DEFAULT_PINNED_IMAGE, command: "python -m prepare", dependencies: [] },
      { id: "n_2", name: "step-a", image: DEFAULT_PINNED_IMAGE, command: "python -m predict --branch a", dependencies: ["n_1"] },
      { id: "n_3", name: "step-b", image: DEFAULT_PINNED_IMAGE, command: "python -m predict --branch b", dependencies: ["n_1"] },
      { id: "n_4", name: "score", image: DEFAULT_PINNED_IMAGE, command: "python -m score", dependencies: ["n_2", "n_3"] },
    ];
    setNodes(preset);
    setSelectedId("n_1");
  }

  function updateNode(id: string, patch: Partial<DagNodeDef>) {
    if (readOnly) return;
    setNodes(prev => prev.map(n => (n.id === id ? { ...n, ...patch } : n)));
  }

  function toggleDependency(targetId: string, depId: string) {
    if (readOnly) return;
    setNodes(prev =>
      prev.map(n => {
        if (n.id !== targetId) return n;
        const exists = n.dependencies.includes(depId);
        if (exists) {
          return { ...n, dependencies: n.dependencies.filter(d => d !== depId) };
        }
        if (wouldCreateCycle(prev, targetId, depId)) return n;
        return { ...n, dependencies: [...n.dependencies, depId] };
      }),
    );
  }

  function handleDeleteNode(id: string) {
    if (readOnly || nodes.length <= 1) return;
    setNodes(prev => {
      const remaining = prev
        .filter(n => n.id !== id)
        .map(n => ({ ...n, dependencies: n.dependencies.filter(d => d !== id) }));
      if (selectedId === id) setSelectedId(remaining[0]?.id ?? "");
      return remaining;
    });
  }

  async function handleSave(publishAfter = false) {
    if (readOnly || !templateId || !wftName.trim() || nodes.length === 0) return;
    setError(null);
    setNotice(null);

    // Ensure unique step names
    const normalizedNames = nodes.map(n => sanitizeStepName(n.name));
    if (new Set(normalizedNames).size !== normalizedNames.length) {
      setError(isZh ? "DAG 中存在重名步骤节点，请确保每个步骤名称唯一。" : "Duplicate step names detected in DAG.");
      return;
    }

    const nameById = new Map(nodes.map((n, i) => [n.id, normalizedNames[i]]));
    const splitCmd = (s: string) => s.trim().split(/\s+/).filter(Boolean);

    const dagTasks = nodes.map(n => {
      const taskName = nameById.get(n.id)!;
      const deps = n.dependencies.map(d => nameById.get(d)).filter((x): x is string => Boolean(x));
      return {
        name: taskName,
        template: taskName,
        ...(deps.length > 0 ? { dependencies: deps } : {}),
      };
    });

    const containerTemplates = nodes.map(n => ({
      name: nameById.get(n.id)!,
      container: {
        image: n.image.trim(),
        command: splitCmd(n.command),
      },
    }));

    const properties: Record<string, Record<string, unknown>> = {};
    for (const row of paramRows) {
      const key = row.name.trim();
      if (!key) continue;
      const def: Record<string, unknown> = { type: row.type };
      const enums = row.enumValues
        .split(",")
        .map(s => s.trim())
        .filter(Boolean);
      if (enums.length > 0 && row.type === "string") def.enum = enums;
      properties[key] = def;
    }

    const payload = {
      template_id: templateId,
      bound_model_id: boundModelId || null,
      compatible_template_versions: compatibleVersions,
      namespace: namespace.trim() || "cedar-eval",
      workflow_template_name: wftName.trim(),
      workflow_template_spec: {
        apiVersion: "argoproj.io/v1alpha1",
        kind: "WorkflowTemplate",
        metadata: { name: wftName.trim() },
        spec: {
          entrypoint: "dag",
          arguments: { parameters: [{ name: "run_manifest_uri" }, { name: "output_prefix" }] },
          templates: [
            { name: "dag", dag: { tasks: dagTasks } },
            ...containerTemplates,
          ],
        },
      },
      resource_preset: {
        cpu: cpuPreset.trim() || "2",
        memory: memPreset.trim() || "4Gi",
        gpu: Number(gpuPreset || "0"),
      },
      input_schema: Object.keys(properties).length > 0 ? { type: "object", properties } : {},
    };

    setSaving(true);
    const res =
      mode === "edit_draft" && sourceVersion
        ? await updateRunnerVersionApi(workspaceId, runner.id, sourceVersion.id, payload)
        : await createRunnerVersionApi(workspaceId, runner.id, payload);
    if (!res.ok) {
      setSaving(false);
      setError(res.error?.message ?? "Failed to save DAG");
      return;
    }

    if (publishAfter) {
      const pubRes = await publishRunnerVersionApi(workspaceId, runner.id, res.data.id);
      setSaving(false);
      if (!pubRes.ok) {
        setError(pubRes.error?.message ?? "Saved draft, but publish failed");
        await onSaved();
        return;
      }
      await onSaved();
      onBack();
      return;
    }

    setSaving(false);
    setNotice(
      isZh
        ? `DAG 草稿版本 v${res.data.version} 已保存（含 ${nodes.length} 个节点、${edges.length} 条依赖边）。`
        : `Saved DAG draft v${res.data.version} (${nodes.length} nodes, ${edges.length} edges).`,
    );
    await onSaved();
  }

  return (
    <div className="space-y-5">
      {/* Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" onPress={onBack}>
            <ArrowLeft className="h-3.5 w-3.5" />
            {isZh ? "返回 Runners" : "Back to Runners"}
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <GitBranch className="h-4 w-4 text-[#6366f1]" />
              <h1 className="text-lg font-bold text-[#1e1b2e]">
                {runner.name} · Argo DAG {isZh ? "可视化编排" : "Pipeline Designer"}
              </h1>
              <Chip
                size="sm"
                variant="soft"
                color={mode === "view_published" ? "success" : "warning"}
              >
                {mode === "view_published" && sourceVersion
                  ? `v${sourceVersion.version} · published`
                  : mode === "edit_draft" && sourceVersion
                    ? `v${sourceVersion.version} · draft`
                    : isZh
                      ? `新版本 v${runner.versions.length + 1} (草稿)`
                      : `New v${runner.versions.length + 1} (draft)`}
              </Chip>
            </div>
            <p className="text-xs text-[#64607a]">
              {isZh
                ? "支持任意拓扑分流（Fan-out：一个步骤下游并行挂接 A/B 多个分支）与汇合（Fan-in），自动防成环。"
                : "Supports arbitrary fan-out branching (A/B parallel steps) and fan-in merging with automatic cycle prevention."}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {readOnly ? (
            onSwitchToClone && (
              <Button size="sm" variant="primary" onPress={onSwitchToClone}>
                <Copy className="h-3.5 w-3.5" />
                {isZh ? "基于此版本派生新草稿编辑" : "Clone to New Draft"}
              </Button>
            )
          ) : (
            <>
              <Button size="sm" variant="secondary" isDisabled={saving} onPress={() => void handleSave(false)}>
                <Save className="h-3.5 w-3.5" />
                {isZh ? "保存草稿" : "Save Draft"}
              </Button>
              <Button size="sm" variant="primary" isDisabled={saving} onPress={() => void handleSave(true)}>
                <Rocket className="h-3.5 w-3.5" />
                {isZh ? "保存并发布版本" : "Save & Publish"}
              </Button>
            </>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}

      {/* Metadata & Resource Ribbon */}
      <div className="rounded-2xl border border-[#e7e4f3] bg-white p-4 space-y-3">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
          <div className="md:col-span-2 space-y-1">
            <label className="text-[11px] font-semibold text-[#64607a]">
              {isZh ? "绑定标注模板" : "Target Template"}
            </label>
            <CedarSelect
              value={templateId}
              onChange={val => {
                if (readOnly) return;
                setTemplateId(val);
                setCompatibleVersions([]);
              }}
              options={templates.map(t => ({ value: t.id, label: t.name }))}
            />
            {(() => {
              const selectedTpl = templates.find(t => t.id === templateId);
              const tplVers = (selectedTpl?.versions ?? []).map(v => v.version).sort((a, b) => a - b);
              if (tplVers.length === 0) return null;
              return (
                <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10px]">
                  <span className="text-[#64607a]">{isZh ? "兼容版本：" : "Compat:"}</span>
                  <button
                    type="button"
                    disabled={readOnly}
                    onClick={() => setCompatibleVersions([])}
                    className={`rounded px-1.5 py-0.5 font-semibold transition-colors ${
                      compatibleVersions.length === 0
                        ? "bg-cedar-primary text-white"
                        : "bg-cedar-surface-muted text-cedar-muted hover:text-cedar-ink"
                    }`}
                  >
                    {isZh ? "全部" : "All"}
                  </button>
                  {tplVers.map(vNum => {
                    const active = compatibleVersions.includes(vNum);
                    return (
                      <button
                        key={vNum}
                        type="button"
                        disabled={readOnly}
                        onClick={() =>
                          setCompatibleVersions(prev =>
                            prev.includes(vNum) ? prev.filter(x => x !== vNum) : [...prev, vNum].sort((a, b) => a - b),
                          )
                        }
                        className={`rounded px-1.5 py-0.5 font-mono font-semibold transition-colors ${
                          active
                            ? "bg-cedar-primary text-white"
                            : "bg-cedar-surface-muted text-cedar-muted hover:text-cedar-ink"
                        }`}
                      >
                        v{vNum}
                      </button>
                    );
                  })}
                </div>
              );
            })()}
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-semibold text-[#64607a]">
              {isZh ? "绑定被测模型" : "Bound Model"}
            </label>
            <CedarSelect
              value={boundModelId}
              onChange={val => !readOnly && setBoundModelId(val)}
              placeholder={isZh ? "不限定（通用）" : "Any Model"}
              options={models.map(m => ({
                value: m.id,
                label: `${m.name} (${m.versions.length}v)`,
              }))}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-semibold text-[#64607a]">WorkflowTemplate 名称</label>
            <Input
              disabled={readOnly}
              value={wftName}
              onChange={e => setWftName(e.target.value)}
              placeholder="cedar-asr-dag-v2"
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-semibold text-[#64607a]">Namespace</label>
            <Input
              disabled={readOnly}
              value={namespace}
              onChange={e => setNamespace(e.target.value)}
              placeholder="cedar-eval"
            />
          </div>
          <div className="flex items-end">
            <Button size="sm" variant="secondary" className="w-full" onPress={() => setShowParams(s => !s)}>
              <Sliders className="h-3.5 w-3.5" />
              {isZh ? `资源与参数 (${paramRows.length})` : `Params (${paramRows.length})`}
            </Button>
          </div>
        </div>

        {showParams && (
          <div className="grid grid-cols-1 gap-4 border-t border-[#f0eef7] pt-3 md:grid-cols-12">
            <div className="md:col-span-4 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#64607a]">
                <Cpu className="h-3.5 w-3.5 text-[#6366f1]" />
                {isZh ? "默认计算资源" : "Resource Preset"}
              </div>
              <div className="grid grid-cols-3 gap-2">
                <Input disabled={readOnly} value={cpuPreset} onChange={e => setCpuPreset(e.target.value)} placeholder="CPU" />
                <Input disabled={readOnly} value={memPreset} onChange={e => setMemPreset(e.target.value)} placeholder="Mem" />
                <Input disabled={readOnly} value={gpuPreset} onChange={e => setGpuPreset(e.target.value)} placeholder="GPU" />
              </div>
            </div>
            <div className="md:col-span-8 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "运行时输入参数（发起评测时自动生成表单）" : "Runtime Input Parameters"}
                </span>
                {!readOnly && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onPress={() => setParamRows(prev => [...prev, { name: "", type: "string", enumValues: "" }])}
                  >
                    <Plus className="h-3 w-3" />
                    {isZh ? "添加参数" : "Add"}
                  </Button>
                )}
              </div>
              <div className="space-y-1.5">
                {paramRows.map((row, idx) => (
                  <div key={idx} className="grid grid-cols-12 items-center gap-2">
                    <Input
                      disabled={readOnly}
                      className="col-span-4"
                      placeholder="language"
                      value={row.name}
                      onChange={e =>
                        setParamRows(prev => prev.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)))
                      }
                    />
                    <div className="col-span-3">
                      <CedarSelect
                        value={row.type}
                        onChange={val =>
                          !readOnly &&
                          setParamRows(prev =>
                            prev.map((r, i) => (i === idx ? { ...r, type: val as ParamFieldRow["type"] } : r)),
                          )
                        }
                        options={[
                          { value: "string", label: "String" },
                          { value: "integer", label: "Integer" },
                          { value: "number", label: "Number" },
                          { value: "boolean", label: "Boolean" },
                        ]}
                      />
                    </div>
                    <Input
                      disabled={readOnly || row.type !== "string"}
                      className="col-span-4"
                      placeholder="zh,en"
                      value={row.enumValues}
                      onChange={e =>
                        setParamRows(prev =>
                          prev.map((r, i) => (i === idx ? { ...r, enumValues: e.target.value } : r)),
                        )
                      }
                    />
                    {!readOnly && (
                      <Button
                        isIconOnly
                        size="sm"
                        variant="ghost"
                        onPress={() => setParamRows(prev => prev.filter((_, i) => i !== idx))}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-red-500" />
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Main Split: Interactive DAG Canvas (Left) + Selected Node Inspector (Right) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* DAG Canvas */}
        <div className="lg:col-span-8 flex flex-col rounded-2xl border border-[#e7e4f3] bg-white overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#f0eef7] bg-[#faf9fc] px-4 py-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold text-[#1e1b2e]">
              <Layers className="h-3.5 w-3.5 text-[#6366f1]" />
              {isZh ? "Argo DAG 拓扑画布" : "Argo DAG Topology Canvas"}
              <Chip size="sm" variant="soft" color="accent">
                {nodes.length} {isZh ? "节点" : "nodes"} · {edges.length} {isZh ? "依赖边" : "edges"}
              </Chip>
            </div>
            {!readOnly && (
              <div className="flex items-center gap-1.5">
                <Button size="sm" variant="ghost" onPress={handleLoadFanOutPreset}>
                  <GitFork className="h-3.5 w-3.5" />
                  {isZh ? "分流/汇合示例" : "Fan-out Preset"}
                </Button>
                <Button size="sm" variant="secondary" onPress={() => handleAddBranch(null)}>
                  <Plus className="h-3.5 w-3.5" />
                  {isZh ? "添加根节点" : "Add Root Step"}
                </Button>
              </div>
            )}
          </div>

          <div
            className="relative overflow-auto bg-[radial-gradient(#e4e0f2_1px,transparent_1px)] [background-size:18px_18px]"
            style={{ minHeight: 420 }}
          >
            <div className="relative" style={{ width: layout.canvasW, height: layout.canvasH }}>
              {/* SVG Edges Layer */}
              <svg
                width={layout.canvasW}
                height={layout.canvasH}
                className="pointer-events-none absolute inset-0"
              >
                <defs>
                  <marker
                    id="dag-arrow"
                    markerWidth="8"
                    markerHeight="8"
                    refX="7"
                    refY="4"
                    orient="auto"
                  >
                    <path d="M0,1 L7,4 L0,7 Z" fill="#a5b4fc" />
                  </marker>
                  <marker
                    id="dag-arrow-active"
                    markerWidth="8"
                    markerHeight="8"
                    refX="7"
                    refY="4"
                    orient="auto"
                  >
                    <path d="M0,1 L7,4 L0,7 Z" fill="#6366f1" />
                  </marker>
                </defs>
                {edges.map(edge => {
                  const p1 = layout.posById.get(edge.from)!;
                  const p2 = layout.posById.get(edge.to)!;
                  const x1 = p1.x + layout.NODE_W;
                  const y1 = p1.y + layout.NODE_H / 2;
                  const x2 = p2.x;
                  const y2 = p2.y + layout.NODE_H / 2;
                  const dx = Math.max(40, (x2 - x1) * 0.5);
                  const isHighlighted = edge.from === selectedNode?.id || edge.to === selectedNode?.id;
                  return (
                    <path
                      key={`${edge.from}->${edge.to}`}
                      d={`M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`}
                      fill="none"
                      stroke={isHighlighted ? "#6366f1" : "#c7d2fe"}
                      strokeWidth={isHighlighted ? 2.5 : 2}
                      markerEnd={isHighlighted ? "url(#dag-arrow-active)" : "url(#dag-arrow)"}
                    />
                  );
                })}
              </svg>

              {/* Node Cards Layer */}
              {nodes.map(node => {
                const pos = layout.posById.get(node.id);
                if (!pos) return null;
                const isSelected = node.id === selectedNode?.id;
                const childCount = nodes.filter(n => n.dependencies.includes(node.id)).length;
                return (
                  <div
                    key={node.id}
                    onClick={() => setSelectedId(node.id)}
                    style={{
                      left: pos.x,
                      top: pos.y,
                      width: layout.NODE_W,
                      height: layout.NODE_H,
                    }}
                    className={`absolute flex flex-col justify-between rounded-xl border p-3 cursor-pointer transition-all bg-white ${
                      isSelected
                        ? "border-[#6366f1] ring-2 ring-[#6366f1]/20 shadow-md"
                        : "border-[#e4e0f2] hover:border-[#a5b4fc] shadow-xs"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="truncate text-xs font-bold text-[#1e1b2e]">{node.name}</span>
                      {childCount > 1 && (
                        <Chip size="sm" variant="soft" color="accent">
                          <GitFork className="mr-0.5 inline h-2.5 w-2.5" />
                          {childCount}
                        </Chip>
                      )}
                    </div>
                    <div className="truncate font-mono text-[10px] text-[#64607a]">{node.command}</div>
                    <div className="flex items-center justify-between gap-1 pt-1 border-t border-[#f3f1f8]">
                      <span className="truncate font-mono text-[10px] text-[#8e8aa6]">
                        {node.dependencies.length === 0
                          ? isZh
                            ? "入口节点"
                            : "Entry"
                          : `${node.dependencies.length} ${isZh ? "上游" : "up"}`}
                      </span>
                      {!readOnly && (
                        <button
                          type="button"
                          onClick={e => {
                            e.stopPropagation();
                            handleAddBranch(node.id);
                          }}
                          className="inline-flex items-center gap-0.5 rounded-md bg-[#eef2ff] px-1.5 py-0.5 text-[10px] font-semibold text-[#4f46e5] hover:bg-[#e0e7ff]"
                        >
                          <Plus className="h-2.5 w-2.5" />
                          {isZh ? "分流下游" : "Branch"}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Property Inspector */}
        <div className="lg:col-span-4 rounded-2xl border border-[#e7e4f3] bg-white p-4 space-y-4">
          <div className="flex items-center justify-between border-b border-[#f0eef7] pb-2.5">
            <span className="text-xs font-bold uppercase tracking-wider text-[#64607a]">
              {isZh ? "步骤节点属性" : "Step Node Inspector"}
            </span>
            {selectedNode && !readOnly && nodes.length > 1 && (
              <Button size="sm" variant="danger-soft" onPress={() => handleDeleteNode(selectedNode.id)}>
                <Trash2 className="h-3.5 w-3.5" />
                {isZh ? "删除" : "Delete"}
              </Button>
            )}
          </div>

          {selectedNode ? (
            <div className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "步骤名称（如 step-a / step-b）" : "Step Name (e.g. step-a / step-b)"}
                </label>
                <Input
                  disabled={readOnly}
                  value={selectedNode.name}
                  onChange={e => updateNode(selectedNode.id, { name: e.target.value })}
                  placeholder="step-a"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "上游依赖步骤（可多选实现汇合）" : "Upstream Dependencies (multi-select for merge)"}
                </label>
                <div className="flex flex-wrap gap-1.5 rounded-xl border border-[#eceaf4] bg-[#faf9fc] p-2.5">
                  {nodes.filter(n => n.id !== selectedNode.id).length === 0 ? (
                    <span className="text-xs text-[#8e8aa6]">{isZh ? "无其他可选节点" : "No other nodes"}</span>
                  ) : (
                    nodes
                      .filter(n => n.id !== selectedNode.id)
                      .map(other => {
                        const checked = selectedNode.dependencies.includes(other.id);
                        const cyclic = !checked && wouldCreateCycle(nodes, selectedNode.id, other.id);
                        return (
                          <button
                            key={other.id}
                            type="button"
                            disabled={readOnly || cyclic}
                            onClick={() => toggleDependency(selectedNode.id, other.id)}
                            title={cyclic ? (isZh ? "选择此节点会形成环路" : "Would create cycle") : other.name}
                            className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                              checked
                                ? "border-[#6366f1] bg-[#eef2ff] text-[#4f46e5]"
                                : cyclic
                                  ? "border-dashed border-[#e5e2f0] bg-transparent text-[#b8b4cc] cursor-not-allowed"
                                  : "border-[#e4e0f2] bg-white text-[#4b4661] hover:border-[#a5b4fc]"
                            }`}
                          >
                            {checked ? "✓ " : "+ "}
                            {other.name}
                          </button>
                        );
                      })
                  )}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "固定镜像 Digest（必须含 @sha256:）" : "Pinned Container Image (@sha256)"}
                </label>
                <Input
                  disabled={readOnly}
                  className="font-mono text-xs"
                  value={selectedNode.image}
                  onChange={e => updateNode(selectedNode.id, { image: e.target.value })}
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-[#64607a]">
                  {isZh ? "容器执行命令" : "Container Command"}
                </label>
                <Input
                  disabled={readOnly}
                  className="font-mono text-xs"
                  value={selectedNode.command}
                  onChange={e => updateNode(selectedNode.id, { command: e.target.value })}
                />
              </div>

              {!readOnly && (
                <div className="pt-2 border-t border-[#f0eef7]">
                  <Button
                    size="sm"
                    variant="secondary"
                    className="w-full"
                    onPress={() => handleAddBranch(selectedNode.id)}
                  >
                    <GitFork className="h-3.5 w-3.5" />
                    {isZh
                      ? `在「${selectedNode.name}」下游分流添加子步骤`
                      : `Add Downstream Branch from "${selectedNode.name}"`}
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <div className="py-8 text-center text-xs text-[#8e8aa6]">
              {isZh ? "在左侧画布点击任意节点查看或编辑属性" : "Click any node on the canvas to inspect"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
