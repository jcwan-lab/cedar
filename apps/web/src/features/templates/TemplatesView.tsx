import { RecordId } from "../../components/RecordId";
import { CedarSelect } from "../../components/CedarSelect";
import { usePageLayer, useLocalLinks } from "../navigator/PageState";
import { useEffect, useState, useRef, useMemo } from "react";
import { Button, Chip, Input } from "@heroui/react";
import {
  ArrowLeft,
  AudioLines,
  CheckCircle2,
  Code2,
  Eye,
  FileCheck2,
  FileText,
  GitBranchPlus,
  Image as ImageIcon,
  Layers,
  Pencil,
  Play,
  Plus,
  Sparkles,
  Type,
} from "lucide-react";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  createTemplateVersionApi,
  createWorkspaceTemplate,
  fetchWorkspaceTemplates,
  publishWorkspaceTemplateVersion,
  updateTemplateVersionApi,
  validateSampleOnServer,
} from "../../core/api/templates";
import type { Locale } from "../../core/enums";
import type { CreateTemplatePayload, TemplateItem, TemplateVersion } from "../../core/types/templates";
import { validateSampleClientSide } from "../../core/validation/templateValidator";
import { TemplateDesigner, type TemplateDesignerInitialDraft } from "./TemplateDesigner";

interface TemplatesViewProps {
  workspaceId: string;
  locale: Locale;
}

type TemplateDetailTab = "versions" | "schema" | "validate";

function parseFieldValueBySchema(raw: string, propSchema?: Record<string, unknown>): unknown {
  const schemaType = typeof propSchema?.type === "string" ? propSchema.type : "string";
  const trimmed = raw.trim();
  if (schemaType === "boolean") {
    if (trimmed.toLowerCase() === "true") return true;
    if (trimmed.toLowerCase() === "false") return false;
    return raw;
  }
  if (schemaType === "number" || schemaType === "integer") {
    const parsed = Number(trimmed);
    if (!Number.isNaN(parsed) && trimmed !== "") return parsed;
    return raw;
  }
  if (schemaType === "array" || schemaType === "object") {
    try {
      return JSON.parse(trimmed);
    } catch {
      return raw;
    }
  }
  return raw;
}

function renderUiPreviewWidget(
  zone: "input" | "annotation",
  key: string,
  label: string,
  component: string,
  propSchema: Record<string, unknown> | undefined,
  required: boolean,
  isZh: boolean,
) {
  const schemaType = String(propSchema?.type ?? "string");
  const enumOpts = Array.isArray(propSchema?.enum)
    ? propSchema.enum.map(String)
    : Array.isArray((propSchema?.items as Record<string, unknown> | undefined)?.enum)
      ? ((propSchema?.items as Record<string, unknown>).enum as unknown[]).map(String)
      : [];
  const comp = component.toLowerCase();
  const isAudio = comp.includes("audio") || key.toLowerCase().includes("audio");
  const isImage = comp.includes("image") || key.toLowerCase().includes("image");
  const isTextArea = comp.includes("transcript") || comp.includes("textarea") || comp.includes("asr") || key.toLowerCase().includes("transcript");
  const isBool = comp === "boolean" || schemaType === "boolean";
  const isNum = comp === "slider" || comp === "number" || schemaType === "number" || schemaType === "integer";

  return (
    <div key={`${zone}-${key}`} className="rounded-xl border border-cedar-separator bg-cedar-bg p-3.5 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-semibold text-cedar-ink">{label || key}</span>
          {required && <span className="text-xs font-bold text-red-500">*</span>}
        </div>
        <div className="flex items-center gap-1.5">
          <span className="rounded bg-cedar-surface-muted px-1.5 py-0.5 font-mono text-[10px] text-cedar-muted">
            {key}
          </span>
          <Chip size="sm" variant="soft" color={zone === "annotation" ? "accent" : "default"}>
            {component || schemaType}
          </Chip>
        </div>
      </div>

      {isAudio ? (
        <div className="flex items-center gap-3 rounded-lg border border-indigo-200 bg-white px-3 py-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-cedar-primary text-white">
            <Play className="h-3.5 w-3.5 ml-0.5" />
          </div>
          <div className="flex-1 space-y-1">
            <div className="flex items-center justify-between text-[11px] text-cedar-muted">
              <span className="inline-flex items-center gap-1 font-medium text-cedar-ink">
                <AudioLines className="h-3.5 w-3.5 text-cedar-primary" />
                {isZh ? "音频播放器组件" : "Audio Player Component"}
              </span>
              <span className="font-mono text-[10px]">00:00 / 00:12</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-cedar-surface-muted">
              <div className="h-full w-1/3 rounded-full bg-cedar-primary" />
            </div>
          </div>
        </div>
      ) : isImage ? (
        <div className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-cedar-border bg-white py-5 text-xs text-cedar-muted">
          <ImageIcon className="h-4 w-4 text-cedar-primary" />
          {isZh ? "图片展示组件预览" : "Image Display Preview"}
        </div>
      ) : enumOpts.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {enumOpts.map((opt, idx) => (
            <span
              key={opt}
              className={`rounded-lg border px-2.5 py-1 text-xs font-medium ${
                idx === 0
                  ? "border-cedar-primary bg-cedar-primary-soft text-cedar-primary-hover"
                  : "border-cedar-border bg-white text-cedar-muted"
              }`}
            >
              {opt}
            </span>
          ))}
        </div>
      ) : isBool ? (
        <div className="inline-flex items-center gap-2 rounded-lg border border-cedar-border bg-white px-3 py-1.5 text-xs text-cedar-muted">
          <span className="inline-block h-4 w-7 rounded-full bg-cedar-primary/30 p-0.5">
            <span className="block h-3 w-3 rounded-full bg-cedar-primary" />
          </span>
          {isZh ? "布尔开关组件 (true / false)" : "Boolean Switch (true / false)"}
        </div>
      ) : isNum ? (
        <div className="flex items-center gap-3 rounded-lg border border-cedar-border bg-white px-3 py-2 text-xs text-cedar-muted">
          <div className="h-1.5 flex-1 rounded-full bg-cedar-surface-muted">
            <div className="h-full w-1/2 rounded-full bg-cedar-primary" />
          </div>
          <span className="font-mono font-semibold text-cedar-ink">0</span>
        </div>
      ) : isTextArea ? (
        <div className="rounded-lg border border-cedar-border bg-white px-3 py-2.5 text-xs text-cedar-subtle min-h-[64px]">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-cedar-muted mb-1">
            <Type className="h-3.5 w-3.5 text-cedar-primary" />
            {isZh ? "多行文本 / 转写输入框组件" : "Multiline Text / Transcript Input"}
          </div>
          {isZh ? "在此输入转写文本或标注内容..." : "Enter transcript or annotation text here..."}
        </div>
      ) : zone === "input" ? (
        <div className="rounded-lg border border-cedar-border bg-white px-3 py-2 text-xs text-cedar-muted flex items-center gap-2">
          <FileText className="h-3.5 w-3.5 text-cedar-primary shrink-0" />
          <span>{isZh ? "只读输入文本展示组件" : "Read-only input text display"}</span>
        </div>
      ) : (
        <div className="rounded-lg border border-cedar-border bg-white px-3 py-2 text-xs text-cedar-subtle">
          {isZh ? "单行文本输入组件..." : "Text input field..."}
        </div>
      )}
    </div>
  );
}

function TemplateVisualPreview({ ver, isZh }: { ver: TemplateVersion; isZh: boolean }) {
  const inputProps = (ver.input_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
  const annProps = (ver.annotation_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
  const inputReq = new Set(Array.isArray(ver.input_schema?.required) ? ver.input_schema.required.map(String) : []);
  const annReq = new Set(Array.isArray(ver.annotation_schema?.required) ? ver.annotation_schema.required.map(String) : []);

  const rawUiItems = Array.isArray((ver.ui_schema as Record<string, unknown> | undefined)?.items)
    ? ((ver.ui_schema as Record<string, unknown>).items as Array<Record<string, unknown>>)
    : [];

  const uiMetaByKey = new Map<string, { label: string; component: string }>();
  for (const item of rawUiItems) {
    const k = String(item.key ?? "");
    const zone = String(item.zone ?? "");
    if (k) {
      uiMetaByKey.set(`${zone}:${k}`, {
        label: String(item.label ?? k),
        component: String(item.component ?? ""),
      });
    }
  }

  const inputKeys = Object.keys(inputProps);
  const annKeys = Object.keys(annProps);

  return (
    <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator pb-3">
        <div className="flex items-center gap-2">
          <Eye className="h-4 w-4 text-cedar-primary" />
          <h3 className="text-sm font-bold text-cedar-ink">
            {isZh ? `可视化 UI 组件预览 · v${ver.version}` : `Live UI Component Preview · v${ver.version}`}
          </h3>
          <Chip size="sm" variant="soft">{ver.renderer_key}</Chip>
        </div>
        <span className="text-xs text-cedar-muted">
          {isZh
            ? `${inputKeys.length} 个输入组件 · ${annKeys.length} 个标注组件`
            : `${inputKeys.length} input widget(s) · ${annKeys.length} annotation widget(s)`}
        </span>
      </div>

      {ver.renderer_key === "dialogue_graph" ? (
        <div className="rounded-xl border border-indigo-200 bg-cedar-primary-soft/30 px-4 py-6 text-center text-xs text-cedar-ink">
          {isZh
            ? "内置多轮对话图编辑器（Dialogue Graph Editor）：支持分支节点、角色切换与边顺序编排。"
            : "Built-in Dialogue Graph Editor: supports multi-turn branching nodes, speaker roles, and ordered edges."}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="space-y-2.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "输入材料区（Input Components）" : "Input Material Components"}
            </div>
            {inputKeys.length === 0 ? (
              <div className="rounded-xl border border-dashed border-cedar-border py-6 text-center text-xs text-cedar-subtle">
                {isZh ? "无输入组件" : "No input components"}
              </div>
            ) : (
              inputKeys.map(k => {
                const meta = uiMetaByKey.get(`input:${k}`);
                return renderUiPreviewWidget(
                  "input",
                  k,
                  meta?.label || String(inputProps[k]?.title ?? k),
                  meta?.component || String(inputProps[k]?.format ?? inputProps[k]?.type ?? "text"),
                  inputProps[k],
                  inputReq.has(k),
                  isZh,
                );
              })
            )}
          </div>

          <div className="space-y-2.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isZh ? "标注控件区（Annotation Components）" : "Annotation Form Components"}
            </div>
            {annKeys.length === 0 ? (
              <div className="rounded-xl border border-dashed border-cedar-border py-6 text-center text-xs text-cedar-subtle">
                {isZh ? "无标注组件" : "No annotation components"}
              </div>
            ) : (
              annKeys.map(k => {
                const meta = uiMetaByKey.get(`annotation:${k}`);
                return renderUiPreviewWidget(
                  "annotation",
                  k,
                  meta?.label || String(annProps[k]?.title ?? k),
                  meta?.component || String(annProps[k]?.format ?? annProps[k]?.type ?? "text"),
                  annProps[k],
                  annReq.has(k),
                  isZh,
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function TemplatesView({ workspaceId, locale }: TemplatesViewProps) {
  const isZh = locale === "zh-CN";
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [designerOpen, setDesignerOpen] = useState(false);
  const [designerDraft, setDesignerDraft] = useState<TemplateDesignerInitialDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Full-Page Template Detail Workspace
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [detailTab, setDetailTab] = useState<TemplateDetailTab>("versions");

  // Validation testbench state
  const [valInputs, setValInputs] = useState<Record<string, string>>({});
  const [valAnnotations, setValAnnotations] = useState<Record<string, string>>({});
  const [valResult, setValResult] = useState<{
    valid: boolean;
    localIssues: Array<{ path: string; message: string }>;
    apiIssues: Array<{ path: string; message: string }>;
  } | null>(null);

  async function load() {
    setError(null);
    const res = await fetchWorkspaceTemplates(workspaceId);
    if (res.ok) {
      setTemplates(res.data);
      const urlTemplateId = new URLSearchParams(window.location.search).get("templateId");
      if (urlTemplateId && !selectedTemplateId) {
        const match = res.data.find(t => t.id === urlTemplateId);
        if (match) {
          setSelectedTemplateId(match.id);
          setSelectedVersionId(match.versions[0]?.id ?? null);
        }
      }
    } else setError(res.error?.message ?? "Failed to load templates");
  }

  useEffect(() => {
    void load();
  }, [workspaceId]);

  function openNewTemplateDesigner() {
    setError(null);
    setDesignerDraft(null);
    setDesignerOpen(true);
  }

  function openEditDraftDesigner(tpl: TemplateItem, ver: TemplateVersion) {
    setError(null);
    setDesignerDraft({
      mode: "edit_draft",
      templateId: tpl.id,
      versionId: ver.id,
      versionNumber: ver.version,
      name: tpl.name,
      description: tpl.description,
      input_schema: ver.input_schema,
      annotation_schema: ver.annotation_schema,
      ui_schema: ver.ui_schema,
    });
    setDesignerOpen(true);
  }

  function openNewVersionDesigner(tpl: TemplateItem, baseVer: TemplateVersion) {
    setError(null);
    setDesignerDraft({
      mode: "new_version",
      templateId: tpl.id,
      versionNumber: baseVer.version,
      name: tpl.name,
      description: tpl.description,
      input_schema: baseVer.input_schema,
      annotation_schema: baseVer.annotation_schema,
      ui_schema: baseVer.ui_schema,
    });
    setDesignerOpen(true);
  }

  async function handleSaveFromDesigner(payload: CreateTemplatePayload) {
    setSaving(true);
    setError(null);
    if (designerDraft?.mode === "edit_draft" && designerDraft.templateId && designerDraft.versionId) {
      const res = await updateTemplateVersionApi(
        workspaceId,
        designerDraft.templateId,
        designerDraft.versionId,
        {
          input_schema: payload.input_schema,
          annotation_schema: payload.annotation_schema,
          ui_schema: payload.ui_schema,
        },
      );
      setSaving(false);
      if (!res.ok) {
        setError(res.error?.message ?? "Failed to update draft version");
        return;
      }
      setDesignerOpen(false);
      setDesignerDraft(null);
      setSelectedTemplateId(designerDraft.templateId);
      setSelectedVersionId(res.data.id);
      await load();
      return;
    }

    if (designerDraft?.mode === "new_version" && designerDraft.templateId) {
      const res = await createTemplateVersionApi(workspaceId, designerDraft.templateId, {
        input_schema: payload.input_schema,
        annotation_schema: payload.annotation_schema,
        ui_schema: payload.ui_schema,
      });
      setSaving(false);
      if (!res.ok) {
        setError(res.error?.message ?? "Failed to create new template version");
        return;
      }
      setDesignerOpen(false);
      setDesignerDraft(null);
      setSelectedTemplateId(designerDraft.templateId);
      setSelectedVersionId(res.data.id);
      await load();
      return;
    }

    const res = await createWorkspaceTemplate(workspaceId, payload);
    setSaving(false);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to save template");
      return;
    }
    setDesignerOpen(false);
    setDesignerDraft(null);
    await load();
  }

  async function handlePublish(tplId: string, verId: string) {
    setError(null);
    const res = await publishWorkspaceTemplateVersion(workspaceId, tplId, verId);
    if (!res.ok) {
      setError(res.error?.message ?? "Publish failed");
      return;
    }
    await load();
  }

  function openTemplateDetail(tpl: TemplateItem, tab: TemplateDetailTab = "versions", ver?: TemplateVersion) {
    const targetVer = ver ?? tpl.versions[tpl.versions.length - 1] ?? null;
    setSelectedTemplateId(tpl.id);
    setSelectedVersionId(targetVer?.id ?? null);
    setDetailTab(tab);
    setValInputs({});
    setValAnnotations({});
    setValResult(null);
  }

  const selectedTemplate = templates.find(t => t.id === selectedTemplateId) ?? null;
  const activeVersion = selectedTemplate?.versions.find(v => v.id === selectedVersionId)
    ?? selectedTemplate?.versions.at(-1) ?? null;
  const validationSequence = useRef(0);
  usePageLayer(designerOpen ? {
    view: "template_designer", template_id: designerDraft?.templateId ?? undefined,
    version_id: designerDraft?.versionId ?? undefined,
  } : null, undefined, 4);
  usePageLayer(selectedTemplate && !designerOpen && (detailTab !== "validate" || activeVersion)
    ? { view: "template", object_id: selectedTemplate.id, template_version_id: activeVersion?.id, template_tab: detailTab }
    : null, selectedTemplate?.name);
  useEffect(() => {
    validationSequence.current++;
    setValResult(null);
  }, [workspaceId, selectedTemplateId, activeVersion?.id, valInputs, valAnnotations]);
  // Validate in the template UI. Sample fields never enter a chat request.
  useLocalLinks(useMemo(() => selectedTemplate && activeVersion && detailTab === "validate" && !designerOpen
    ? [{
        label: isZh ? "校验当前样本" : "Validate current sample",
        visit: () => void handleRunValidation(selectedTemplate, activeVersion),
      }]
    : [], [workspaceId, selectedTemplate, activeVersion, detailTab, designerOpen, isZh, valInputs, valAnnotations]));

  async function handleRunValidation(template: TemplateItem, version: TemplateVersion) {
    const sequence = ++validationSequence.current;
    const inSchemaProps = (version.input_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
    const annSchemaProps = (version.annotation_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
    const inObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(valInputs)) {
      if (v !== "") inObj[k] = parseFieldValueBySchema(v, inSchemaProps[k]);
    }
    const annObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(valAnnotations)) {
      if (v !== "") annObj[k] = parseFieldValueBySchema(v, annSchemaProps[k]);
    }

    const localIssues = validateSampleClientSide(
      version.input_schema,
      version.annotation_schema,
      inObj,
      annObj,
    );
    const apiRes = await validateSampleOnServer(workspaceId, template.id, version.id, inObj, annObj);
    if (sequence !== validationSequence.current) return;
    const apiIssues = apiRes.ok ? apiRes.data.issues : [
      { path: "API", message: isZh ? "校验服务不可用，请重试。" : "Validation unavailable. Try again." },
    ];
    setValResult({
      valid: localIssues.length === 0 && apiIssues.length === 0 && apiRes.ok,
      localIssues,
      apiIssues,
    });
  }

  if (designerOpen) {
    return (
      <TemplateDesigner
        key={designerDraft ? `${designerDraft.mode}-${designerDraft.templateId}-${designerDraft.versionId ?? "new"}` : "create"}
        locale={locale}
        saving={saving}
        error={error}
        initialDraft={designerDraft}
        onCancel={() => {
          setError(null);
          setDesignerOpen(false);
          setDesignerDraft(null);
        }}
        onSave={handleSaveFromDesigner}
      />
    );
  }

  // === Full-Page Template Detail Workspace (Versions | Schema & Layout | Validation Test) ===
  if (selectedTemplate) {

    const inputProps = (activeVersion?.input_schema?.properties as Record<string, Record<string, unknown>>) ?? {};
    const annProps = (activeVersion?.annotation_schema?.properties as Record<string, Record<string, unknown>>) ?? {};

    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Button size="sm" variant="secondary" onPress={() => setSelectedTemplateId(null)}>
              <ArrowLeft className="h-4 w-4" />
              {isZh ? "返回模板列表" : "Back to Templates"}
            </Button>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-cedar-ink">{selectedTemplate.name}</h1>
                {selectedTemplate.ownership === "system" && (
                  <Chip size="sm" variant="soft" color="accent">
                    <Sparkles className="mr-1 inline h-3 w-3" />
                    {isZh ? "系统内置" : "Built-in"}
                  </Chip>
                )}
                {activeVersion && (
                  <Chip size="sm" variant="soft" color={activeVersion.status === "published" ? "success" : "warning"}>
                    v{activeVersion.version} · {activeVersion.status}
                  </Chip>
                )}
              </div>
              <p className="text-xs text-cedar-muted">
                {selectedTemplate.description || selectedTemplate.id}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {selectedTemplate.ownership !== "system" && activeVersion?.status === "draft" && (
              <Button
                size="sm"
                variant="secondary"
                onPress={() => openEditDraftDesigner(selectedTemplate, activeVersion)}
              >
                <Pencil className="h-3.5 w-3.5" />
                {isZh ? `编辑草稿 v${activeVersion.version}` : `Edit Draft v${activeVersion.version}`}
              </Button>
            )}
            {selectedTemplate.ownership !== "system" && activeVersion && (
              <Button
                size="sm"
                variant="secondary"
                onPress={() => openNewVersionDesigner(selectedTemplate, activeVersion)}
              >
                <GitBranchPlus className="h-3.5 w-3.5" />
                {isZh ? "创建新版本 (v2+)" : "New Version"}
              </Button>
            )}
            {activeVersion?.status === "draft" && (
              <Button
                size="sm"
                variant="primary"
                onPress={() => void handlePublish(selectedTemplate.id, activeVersion.id)}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {isZh ? `发布 v${activeVersion.version}` : `Publish v${activeVersion.version}`}
              </Button>
            )}
          </div>
        </div>

        {/* Full-Page Top Tab Switcher */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-cedar-surface p-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["versions", isZh ? `版本历史 (${selectedTemplate.versions.length})` : `Versions (${selectedTemplate.versions.length})`, <Layers className="h-4 w-4" />],
                ["schema", isZh ? "Schema 与布局结构" : "Schema & Layout", <Code2 className="h-4 w-4" />],
                ["validate", isZh ? "前后端同路径校验" : "Validation Test", <FileCheck2 className="h-4 w-4" />],
              ] as [TemplateDetailTab, string, React.ReactNode][]
            ).map(([key, label, icon]) => (
              <button
                key={key}
                type="button"
                onClick={() => setDetailTab(key)}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition-all ${
                  detailTab === key
                    ? "bg-cedar-primary text-white shadow-xs"
                    : "text-cedar-muted hover:bg-cedar-surface-muted hover:text-cedar-ink"
                }`}
              >
                {icon}
                <span>{label}</span>
              </button>
            ))}
          </div>

          {selectedTemplate.versions.length > 1 && (
            <div className="flex items-center gap-1.5 pr-2">
              {selectedTemplate.versions.map(v => (
                <button
                  key={v.id}
                  type="button"
                  onClick={() => {
                    setSelectedVersionId(v.id);
                    setValResult(null);
                  }}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors ${
                    activeVersion?.id === v.id
                      ? "border-cedar-primary bg-cedar-primary-soft text-cedar-primary-hover"
                      : "border-cedar-border bg-cedar-surface text-cedar-muted hover:text-cedar-ink"
                  }`}
                >
                  v{v.version}
                </button>
              ))}
            </div>
          )}
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
        )}

        {/* Tab 1: Versions */}
        {detailTab === "versions" && (
          <div className="space-y-3">
            {[...selectedTemplate.versions].reverse().map(v => {
              const inKeys = Object.keys((v.input_schema?.properties as Record<string, unknown>) ?? {});
              const annKeys = Object.keys((v.annotation_schema?.properties as Record<string, unknown>) ?? {});
              const isCurrent = activeVersion?.id === v.id;
              return (
                <div
                  key={v.id}
                  className={`rounded-2xl border p-5 space-y-3 transition-colors ${
                    isCurrent
                      ? "border-cedar-primary bg-cedar-surface shadow-xs"
                      : "border-cedar-border bg-cedar-surface"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-cedar-ink">v{v.version}</span>
                      <Chip size="sm" variant="soft" color={v.status === "published" ? "success" : "warning"}>
                        {v.status.toUpperCase()}
                      </Chip>
                      <span className="font-mono text-xs text-cedar-muted">
                        digest: {v.schema_digest.slice(0, 16)}…
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {selectedTemplate.ownership !== "system" && v.status === "draft" && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onPress={() => openEditDraftDesigner(selectedTemplate, v)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                          {isZh ? "编辑草稿" : "Edit Draft"}
                        </Button>
                      )}
                      {selectedTemplate.ownership !== "system" && (
                        <Button
                          size="sm"
                          variant="ghost"
                          onPress={() => openNewVersionDesigner(selectedTemplate, v)}
                        >
                          <GitBranchPlus className="h-3.5 w-3.5" />
                          {isZh ? "基于此版本派生" : "Derive New Version"}
                        </Button>
                      )}
                      {v.status === "draft" && (
                        <Button size="sm" variant="primary" onPress={() => void handlePublish(selectedTemplate.id, v.id)}>
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          {isZh ? "发布此版本" : "Publish"}
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        onPress={() => {
                          setSelectedVersionId(v.id);
                          setDetailTab("schema");
                        }}
                      >
                        <Code2 className="h-3.5 w-3.5" />
                        {isZh ? "查看 Schema" : "Inspect Schema"}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onPress={() => {
                          setSelectedVersionId(v.id);
                          setDetailTab("validate");
                        }}
                      >
                        <FileCheck2 className="h-3.5 w-3.5" />
                        {isZh ? "校验测试" : "Test"}
                      </Button>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {inKeys.map(k => (
                      <Chip key={`in-${k}`} size="sm" variant="soft">
                        in:{k}
                      </Chip>
                    ))}
                    {annKeys.map(k => (
                      <Chip key={`ann-${k}`} size="sm" variant="soft" color="accent">
                        ann:{k}
                      </Chip>
                    ))}
                  </div>
                </div>
              );
            })}
            {activeVersion && <TemplateVisualPreview ver={activeVersion} isZh={isZh} />}
          </div>
        )}

        {/* Tab 2: Schema & Layout */}
        {detailTab === "schema" && activeVersion && (
          <div className="space-y-5">
            <TemplateVisualPreview ver={activeVersion} isZh={isZh} />
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? `输入 Schema（Input · ${Object.keys(inputProps).length} 个字段）` : `Input Schema (${Object.keys(inputProps).length} fields)`}
                </div>
                <pre className="max-h-[420px] overflow-auto rounded-xl border border-cedar-separator bg-cedar-bg p-4 font-mono text-xs text-cedar-ink">
                  {JSON.stringify(activeVersion.input_schema, null, 2)}
                </pre>
              </div>
              <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-3">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? `标注 Schema（Annotation · ${Object.keys(annProps).length} 个字段）` : `Annotation Schema (${Object.keys(annProps).length} fields)`}
                </div>
                <pre className="max-h-[420px] overflow-auto rounded-xl border border-cedar-separator bg-cedar-bg p-4 font-mono text-xs text-cedar-ink">
                  {JSON.stringify(activeVersion.annotation_schema, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        )}

        {/* Tab 3: Full-Page Validation Testbench */}
        {detailTab === "validate" && activeVersion && (
          <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-cedar-separator pb-4">
              <div>
                <h2 className="text-sm font-bold text-cedar-ink">
                  {isZh ? `表单同路径校验测试 · v${activeVersion.version}` : `Form Validation Testbench · v${activeVersion.version}`}
                </h2>
                <p className="text-xs text-cedar-muted">
                  {isZh
                    ? "同时运行前端本地校验与后端 API 校验，验证报错路径 100% 一致。"
                    : "Runs both local UI validator and server API validator side-by-side."}
                </p>
              </div>
              <Button size="sm" variant="primary" onPress={() => void handleRunValidation(selectedTemplate, activeVersion)}>
                <FileCheck2 className="h-3.5 w-3.5" />
                {isZh ? "执行前后端校验" : "Run UI + API Check"}
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <div className="space-y-3">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "输入字段 (Input)" : "Input Fields"}
                </div>
                {Object.keys(inputProps).length === 0 ? (
                  <div className="text-xs text-cedar-subtle">{isZh ? "无输入字段" : "No input fields"}</div>
                ) : (
                  Object.keys(inputProps).map(k => {
                    const propType = String(inputProps[k]?.type ?? "string");
                    return (
                      <div key={k} className="space-y-1">
                        <div className="flex items-center justify-between">
                          <label className="text-xs font-medium text-cedar-ink">{k}</label>
                          <span className="font-mono text-[10px] text-cedar-subtle">{propType}</span>
                        </div>
                        {propType === "boolean" ? (
                          <CedarSelect
                            ariaLabel={k}
                            className="w-full"
                            value={valInputs[k] ?? ""}
                            onChange={value => setValInputs(prev => ({ ...prev, [k]: value }))}
                            placeholder={isZh ? "（未填）" : "(empty)"}
                            options={[{ value: "true", label: "true" }, { value: "false", label: "false" }]}
                          />
                        ) : (
                          <Input
                            value={valInputs[k] ?? ""}
                            placeholder={
                              propType === "number" || propType === "integer"
                                ? "e.g. 5"
                                : propType === "array"
                                  ? 'e.g. ["a","b"]'
                                  : propType === "object"
                                    ? 'e.g. {"k":"v"}'
                                    : ""
                            }
                            onChange={e => setValInputs(prev => ({ ...prev, [k]: e.target.value }))}
                            className="w-full"
                          />
                        )}
                      </div>
                    );
                  })
                )}
              </div>

              <div className="space-y-3">
                <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                  {isZh ? "标注字段 (Annotation)" : "Annotation Fields"}
                </div>
                {Object.keys(annProps).length === 0 ? (
                  <div className="text-xs text-cedar-subtle">{isZh ? "无标注字段" : "No annotation fields"}</div>
                ) : (
                  Object.keys(annProps).map(k => {
                    const propType = String(annProps[k]?.type ?? "string");
                    return (
                      <div key={k} className="space-y-1">
                        <div className="flex items-center justify-between">
                          <label className="text-xs font-medium text-cedar-ink">{k}</label>
                          <span className="font-mono text-[10px] text-cedar-subtle">{propType}</span>
                        </div>
                        {propType === "boolean" ? (
                          <CedarSelect
                            ariaLabel={k}
                            className="w-full"
                            value={valAnnotations[k] ?? ""}
                            onChange={value => setValAnnotations(prev => ({ ...prev, [k]: value }))}
                            placeholder={isZh ? "（未填）" : "(empty)"}
                            options={[{ value: "true", label: "true" }, { value: "false", label: "false" }]}
                          />
                        ) : (
                          <Input
                            value={valAnnotations[k] ?? ""}
                            placeholder={
                              propType === "number" || propType === "integer"
                                ? "e.g. 4.5"
                                : propType === "array"
                                  ? 'e.g. ["clear"]'
                                  : propType === "object"
                                    ? 'e.g. {"note":"ok"}'
                                    : ""
                            }
                            onChange={e => setValAnnotations(prev => ({ ...prev, [k]: e.target.value }))}
                            className="w-full"
                          />
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {valResult && (
              <div
                className={`rounded-xl border p-4 text-xs space-y-3 ${
                  valResult.valid
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-red-200 bg-red-50 text-red-700"
                }`}
              >
                {valResult.valid ? (
                  <strong>{isZh ? "前后端校验全部通过！" : "Both UI and API validation passed!"}</strong>
                ) : (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div className="rounded-lg border border-red-200/80 bg-white/80 p-3 space-y-1">
                      <div className="font-semibold text-red-800">
                        {isZh
                          ? `前端本地校验 (localIssues: ${valResult.localIssues.length})`
                          : `Local UI Validator (localIssues: ${valResult.localIssues.length})`}
                      </div>
                      {valResult.localIssues.length === 0 ? (
                        <div className="text-emerald-700">{isZh ? "无错误" : "No issues"}</div>
                      ) : (
                        valResult.localIssues.map((iss, idx) => (
                          <div key={idx}>
                            <code className="font-semibold">{iss.path}</code>: {iss.message}
                          </div>
                        ))
                      )}
                    </div>
                    <div className="rounded-lg border border-red-200/80 bg-white/80 p-3 space-y-1">
                      <div className="font-semibold text-red-800">
                        {isZh
                          ? `后端 API 校验 (apiIssues: ${valResult.apiIssues.length})`
                          : `Server API Validator (apiIssues: ${valResult.apiIssues.length})`}
                      </div>
                      {valResult.apiIssues.length === 0 ? (
                        <div className="text-emerald-700">{isZh ? "无错误" : "No issues"}</div>
                      ) : (
                        valResult.apiIssues.map((iss, idx) => (
                          <div key={idx}>
                            <code className="font-semibold">{iss.path}</code>: {iss.message}
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    );
  }

  const columns: TableColumnDef<TemplateItem>[] = [
    {
      key: "name",
      header: isZh ? "模板名称" : "Template",
      render: t => (
        <button
          type="button"
          onClick={() => openTemplateDetail(t, "versions")}
          className="text-left group focus-visible:outline-none"
        >
          <div className="flex items-center gap-2">
            <span className="font-semibold text-cedar-ink group-hover:text-cedar-primary transition-colors">
              {t.name}
            </span>
            {t.ownership === "system" && (
              <Chip size="sm" variant="soft" color="accent">
                <Sparkles className="mr-1 inline h-3 w-3" />
                {isZh ? "系统内置" : "Built-in"}
              </Chip>
            )}
          </div>
          <div className="text-xs text-cedar-muted">{t.description}</div>
        </button>
      ),
    },
    {
      key: "fields",
      header: isZh ? "拖拽控件字段" : "Schema Fields",
      render: t => {
        const v = t.versions[t.versions.length - 1];
        const inKeys = Object.keys((v?.input_schema?.properties as Record<string, unknown>) ?? {});
        const annKeys = Object.keys((v?.annotation_schema?.properties as Record<string, unknown>) ?? {});
        return (
          <div className="flex flex-wrap gap-1.5">
            {inKeys.map(k => (
              <Chip key={`i-${k}`} size="sm" variant="soft">
                in:{k}
              </Chip>
            ))}
            {annKeys.map(k => (
              <Chip key={`a-${k}`} size="sm" variant="soft" color="accent">
                ann:{k}
              </Chip>
            ))}
          </div>
        );
      },
    },
    {
      key: "versions",
      header: isZh ? "版本状态" : "Versions",
      render: t => (
        <div className="flex flex-wrap gap-1.5">
          {t.versions.map(v => (
            <span key={v.id} className="inline-flex items-center gap-1">
              <Chip size="sm" variant="soft" color={v.status === "published" ? "success" : "warning"}>
                v{v.version} · {v.status}
              </Chip>
              <RecordId value={v.id} displayId={v.display_id} locale={locale} />
            </span>
          ))}
        </div>
      ),
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: t => {
        const latest = t.versions[t.versions.length - 1];
        if (!latest) return null;
        return (
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            {t.ownership !== "system" && latest.status === "draft" && (
              <Button size="sm" variant="secondary" onPress={() => openEditDraftDesigner(t, latest)}>
                <Pencil className="h-3.5 w-3.5" />
                {isZh ? "编辑草稿" : "Edit Draft"}
              </Button>
            )}
            {t.ownership !== "system" && latest.status === "published" && (
              <Button size="sm" variant="secondary" onPress={() => openNewVersionDesigner(t, latest)}>
                <GitBranchPlus className="h-3.5 w-3.5" />
                {isZh ? "新建版本" : "New Version"}
              </Button>
            )}
            {latest.status === "draft" && (
              <Button size="sm" variant="primary" onPress={() => void handlePublish(t.id, latest.id)}>
                <CheckCircle2 className="h-3.5 w-3.5" />
                {isZh ? `发布 v${latest.version}` : `Publish v${latest.version}`}
              </Button>
            )}
            <Button size="sm" variant="secondary" onPress={() => openTemplateDetail(t, "versions", latest)}>
              <Eye className="h-3.5 w-3.5" />
              {isZh ? "详情与版本" : "Details"}
            </Button>
            <Button size="sm" variant="ghost" onPress={() => openTemplateDetail(t, "validate", latest)}>
              <FileCheck2 className="h-3.5 w-3.5" />
              {isZh ? "校验测试" : "Test Form"}
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "标注模板设计器 (Templates)" : "Annotation Templates"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "采用低代码拖拉拽画布构建输入与标注控件；点击模板可全页进入版本历史、Schema 结构与校验测试工作台。"
              : "Build low-code annotation templates with drag-and-drop widgets; click any template to open its full-page details."}
          </p>
        </div>
        <Button variant="primary" size="sm" onPress={openNewTemplateDesigner}>
          <Plus className="h-4 w-4" />
          {isZh ? "拖拽新建模板" : "New Template (Drag & Drop)"}
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <PaginatedTable
        navigatorView="templates"
        rows={templates}
        rowKey={t => t.id}
        columns={columns}
        locale={locale}
        searchPlaceholder={isZh ? "搜索模板名称..." : "Search templates..."}
        searchFilter={(t, q) => t.name.toLowerCase().includes(q)}
      />
    </div>
  );
}
