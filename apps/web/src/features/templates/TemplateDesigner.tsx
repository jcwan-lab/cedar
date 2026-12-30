import { CedarSelect } from "../../components/CedarSelect";
import { useUnsavedNavigation } from "../../core/navigation/useUnsavedNavigation";
import { useLocalLinks } from "../navigator/PageState";
import { useEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from "react";
import { Button, Chip, Input, Switch, TextArea } from "@heroui/react";
import {
  AlertTriangle,
  AlignLeft,
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  AudioLines,
  Braces,
  CheckSquare,
  ChevronDown,
  Copy,
  Download,
  Eye,
  FileText,
  GripVertical,
  Hash,
  Image as ImageIcon,
  ListChecks,
  Mic,
  Plus,
  Save,
  SlidersHorizontal,
  ToggleLeft,
  Trash2,
  Type,
  Upload,
  Volume2,
} from "lucide-react";
import type { Locale } from "../../core/enums";
import type { CreateTemplatePayload } from "../../core/types/templates";

export type PaletteWidgetKind =
  | "input_prompt"
  | "input_text"
  | "input_audio"
  | "input_audio_list"
  | "input_image"
  | "ann_text"
  | "ann_transcript"
  | "ann_select"
  | "ann_choice"
  | "ann_multi_choice"
  | "ann_slider"
  | "ann_number"
  | "ann_boolean"
  | "ann_json"
  | "ann_asr";

interface PaletteDefinition {
  kind: PaletteWidgetKind;
  zone: "input" | "annotation";
  component: string;
  schemaType: "string" | "number" | "boolean" | "array" | "object";
  labelEn: string;
  labelZh: string;
  defaultKey: string;
  defaultOptions?: string[];
  icon: ReactNode;
}

const PALETTE: PaletteDefinition[] = [
  {
    kind: "input_prompt",
    zone: "input",
    component: "prompt",
    schemaType: "string",
    labelEn: "Prompt / Guide",
    labelZh: "标注指引 / Prompt",
    defaultKey: "prompt",
    icon: <FileText className="h-4 w-4" />,
  },
  {
    kind: "input_text",
    zone: "input",
    component: "text",
    schemaType: "string",
    labelEn: "Text Display",
    labelZh: "文本展示",
    defaultKey: "text",
    icon: <Type className="h-4 w-4" />,
  },
  {
    kind: "input_audio",
    zone: "input",
    component: "audio",
    schemaType: "object",
    labelEn: "Single Audio",
    labelZh: "单音频播放器",
    defaultKey: "audio",
    icon: <Volume2 className="h-4 w-4" />,
  },
  {
    kind: "input_audio_list",
    zone: "input",
    component: "audio_list",
    schemaType: "array",
    labelEn: "Multi-Audio Tracks",
    labelZh: "多音频轨列表",
    defaultKey: "audios",
    icon: <AudioLines className="h-4 w-4" />,
  },
  {
    kind: "input_image",
    zone: "input",
    component: "image",
    schemaType: "string",
    labelEn: "Image Viewer",
    labelZh: "图片展示",
    defaultKey: "image_url",
    icon: <ImageIcon className="h-4 w-4" />,
  },
  {
    kind: "ann_text",
    zone: "annotation",
    component: "text",
    schemaType: "string",
    labelEn: "Short Text",
    labelZh: "单行文本输入",
    defaultKey: "note",
    icon: <Type className="h-4 w-4" />,
  },
  {
    kind: "ann_transcript",
    zone: "annotation",
    component: "transcript",
    schemaType: "string",
    labelEn: "Transcript / Textarea",
    labelZh: "多行转写框",
    defaultKey: "transcript",
    icon: <AlignLeft className="h-4 w-4" />,
  },
  {
    kind: "ann_select",
    zone: "annotation",
    component: "select",
    schemaType: "string",
    labelEn: "Select Dropdown",
    labelZh: "下拉选择",
    defaultKey: "category",
    defaultOptions: ["Option A", "Option B", "Option C"],
    icon: <ChevronDown className="h-4 w-4" />,
  },
  {
    kind: "ann_choice",
    zone: "annotation",
    component: "choice",
    schemaType: "string",
    labelEn: "Radio Group",
    labelZh: "单选评分 / Radio",
    defaultKey: "label",
    defaultOptions: ["1 = No issues", "0 = Minor, acceptable issues", "-1 = Serious issues; needs fixing"],
    icon: <ListChecks className="h-4 w-4" />,
  },
  {
    kind: "ann_multi_choice",
    zone: "annotation",
    component: "multi_choice",
    schemaType: "array",
    labelEn: "Checkbox Group",
    labelZh: "多选标签 / Checkbox",
    defaultKey: "tags",
    defaultOptions: ["clear", "noisy", "overlap"],
    icon: <CheckSquare className="h-4 w-4" />,
  },
  {
    kind: "ann_slider",
    zone: "annotation",
    component: "slider",
    schemaType: "number",
    labelEn: "Slider (1–5)",
    labelZh: "滑块评分 / Slider",
    defaultKey: "mos_score",
    icon: <SlidersHorizontal className="h-4 w-4" />,
  },
  {
    kind: "ann_number",
    zone: "annotation",
    component: "number",
    schemaType: "number",
    labelEn: "Rating / Number",
    labelZh: "数值 / 评分",
    defaultKey: "score",
    icon: <Hash className="h-4 w-4" />,
  },
  {
    kind: "ann_boolean",
    zone: "annotation",
    component: "boolean",
    schemaType: "boolean",
    labelEn: "Switch",
    labelZh: "是否开关 / Switch",
    defaultKey: "is_valid",
    icon: <ToggleLeft className="h-4 w-4" />,
  },
  {
    kind: "ann_json",
    zone: "annotation",
    component: "json_editor",
    schemaType: "object",
    labelEn: "JSON Editor",
    labelZh: "JSON 结构编辑",
    defaultKey: "metadata",
    icon: <Braces className="h-4 w-4" />,
  },
  {
    kind: "ann_asr",
    zone: "annotation",
    component: "asr_annotation",
    schemaType: "array",
    labelEn: "ASR Annotation",
    labelZh: "ASR 分段标注",
    defaultKey: "segments",
    icon: <Mic className="h-4 w-4" />,
  },
];

interface CanvasField {
  id: string;
  kind: PaletteWidgetKind;
  zone: "input" | "annotation";
  component: string;
  schemaType: "string" | "number" | "boolean" | "array" | "object";
  fieldKey: string;
  label: string;
  placeholder: string;
  required: boolean;
  options: string[];
  visibleWhenField: string;
  visibleWhenValue: string;
}

export interface TemplateDesignerInitialDraft {
  mode: "create" | "edit_draft" | "new_version";
  templateId?: string;
  versionId?: string;
  versionNumber?: number;
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  annotation_schema: Record<string, unknown>;
  ui_schema: Record<string, unknown>;
}

interface TemplateDesignerProps {
  locale: Locale;
  saving: boolean;
  error: string | null;
  initialDraft?: TemplateDesignerInitialDraft | null;
  onCancel: () => void;
  onSave: (payload: CreateTemplatePayload) => Promise<void>;
}

function hydrateCanvasFieldsFromDraft(draft: TemplateDesignerInitialDraft, isZh: boolean): CanvasField[] {
  const inputProps = (draft.input_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
  const inputReq = new Set(
    Array.isArray(draft.input_schema?.required)
      ? draft.input_schema.required.filter((k): k is string => typeof k === "string")
      : [],
  );
  const annProps = (draft.annotation_schema?.properties ?? {}) as Record<string, Record<string, unknown>>;
  const annReq = new Set(
    Array.isArray(draft.annotation_schema?.required)
      ? draft.annotation_schema.required.filter((k): k is string => typeof k === "string")
      : [],
  );

  const uiItems = Array.isArray(draft.ui_schema?.items)
    ? (draft.ui_schema.items as Array<Record<string, unknown>>)
    : [];

  const fields: CanvasField[] = [];
  const seen = new Set<string>();

  function resolvePaletteDef(
    zone: "input" | "annotation",
    component: string | undefined,
    schemaDef: Record<string, unknown> | undefined,
  ): PaletteDefinition {
    if (component) {
      const exact = PALETTE.find(p => p.zone === zone && p.component === component);
      if (exact) return exact;
    }
    const schemaType = String(schemaDef?.type ?? "string");
    if (zone === "input") {
      if (schemaType === "array") return PALETTE.find(p => p.kind === "input_audio_list") ?? PALETTE[0];
      if (schemaType === "object") return PALETTE.find(p => p.kind === "input_audio") ?? PALETTE[0];
      return PALETTE.find(p => p.kind === "input_text") ?? PALETTE[0];
    }
    if (schemaType === "boolean") return PALETTE.find(p => p.kind === "ann_boolean") ?? PALETTE[5];
    if (schemaType === "number" || schemaType === "integer") return PALETTE.find(p => p.kind === "ann_number") ?? PALETTE[5];
    if (schemaType === "array") {
      const itemsObj = schemaDef?.items as Record<string, unknown> | undefined;
      if (Array.isArray(itemsObj?.enum)) return PALETTE.find(p => p.kind === "ann_multi_choice") ?? PALETTE[5];
      return PALETTE.find(p => p.kind === "ann_asr") ?? PALETTE[5];
    }
    if (schemaType === "object") return PALETTE.find(p => p.kind === "ann_json") ?? PALETTE[5];
    if (Array.isArray(schemaDef?.enum)) return PALETTE.find(p => p.kind === "ann_choice") ?? PALETTE[5];
    return PALETTE.find(p => p.kind === "ann_transcript") ?? PALETTE[5];
  }

  uiItems.forEach((item, idx) => {
    const rawField = typeof item.field === "string" ? item.field : "";
    const zone: "input" | "annotation" = rawField.startsWith("input.") ? "input" : "annotation";
    const fieldKey = rawField.includes(".") ? rawField.split(".").slice(1).join(".") : rawField || `field_${idx + 1}`;
    const schemaDef = zone === "input" ? inputProps[fieldKey] : annProps[fieldKey];
    const reqSet = zone === "input" ? inputReq : annReq;
    const def = resolvePaletteDef(zone, typeof item.component === "string" ? item.component : undefined, schemaDef);
    const itemsObj = schemaDef?.items as Record<string, unknown> | undefined;
    const opts = Array.isArray(item.options)
      ? item.options.map(String)
      : Array.isArray(schemaDef?.enum)
        ? schemaDef.enum.map(String)
        : Array.isArray(itemsObj?.enum)
          ? itemsObj.enum.map(String)
          : [];
    const vis = item.visible_when && typeof item.visible_when === "object"
      ? (item.visible_when as Record<string, unknown>)
      : null;

    seen.add(`${zone}.${fieldKey}`);
    fields.push({
      id: `fld-init-${idx}-${fieldKey}`,
      kind: def.kind,
      zone,
      component: typeof item.component === "string" ? item.component : def.component,
      schemaType: (typeof schemaDef?.type === "string" ? schemaDef.type : def.schemaType) as CanvasField["schemaType"],
      fieldKey,
      label: typeof item.label === "string" && item.label.trim() ? item.label : fieldKey,
      placeholder: typeof item.placeholder === "string" ? item.placeholder : "",
      required: reqSet.has(fieldKey),
      options: opts,
      visibleWhenField: typeof vis?.field === "string" ? vis.field : "",
      visibleWhenValue: vis?.value !== undefined && vis?.value !== null ? String(vis.value) : "",
    });
  });

  // Append any schema properties not explicitly listed in ui_schema.items
  const extraEntries: Array<["input" | "annotation", string, Record<string, unknown>]> = [
    ...Object.entries(inputProps).map(([k, v]) => ["input", k, v] as ["input", string, Record<string, unknown>]),
    ...Object.entries(annProps).map(([k, v]) => ["annotation", k, v] as ["annotation", string, Record<string, unknown>]),
  ];
  extraEntries.forEach(([zone, fieldKey, schemaDef], idx) => {
    if (seen.has(`${zone}.${fieldKey}`)) return;
    const def = resolvePaletteDef(zone, undefined, schemaDef);
    const reqSet = zone === "input" ? inputReq : annReq;
    const itemsObj = schemaDef?.items as Record<string, unknown> | undefined;
    const opts = Array.isArray(schemaDef?.enum)
      ? schemaDef.enum.map(String)
      : Array.isArray(itemsObj?.enum)
        ? itemsObj.enum.map(String)
        : [];
    fields.push({
      id: `fld-extra-${idx}-${fieldKey}`,
      kind: def.kind,
      zone,
      component: def.component,
      schemaType: (typeof schemaDef?.type === "string" ? schemaDef.type : def.schemaType) as CanvasField["schemaType"],
      fieldKey,
      label: typeof schemaDef?.title === "string" ? schemaDef.title : (isZh ? def.labelZh : fieldKey),
      placeholder: "",
      required: reqSet.has(fieldKey),
      options: opts,
      visibleWhenField: "",
      visibleWhenValue: "",
    });
  });

  return fields;
}

function createFieldFromDef(def: PaletteDefinition, existingKeys: Set<string>, isZh: boolean): CanvasField {
  let key = def.defaultKey;
  let seq = 2;
  while (existingKeys.has(`${def.zone}.${key}`)) {
    key = `${def.defaultKey}_${seq}`;
    seq += 1;
  }
  return {
    id: `fld-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    kind: def.kind,
    zone: def.zone,
    component: def.component,
    schemaType: def.schemaType,
    fieldKey: key,
    label: isZh ? def.labelZh : def.labelEn,
    placeholder: "",
    required: true,
    options: def.defaultOptions ? [...def.defaultOptions] : [],
    visibleWhenField: "",
    visibleWhenValue: "",
  };
}

export function TemplateDesigner({
  locale,
  saving,
  error,
  initialDraft = null,
  onCancel,
  onSave,
}: TemplateDesignerProps) {
  const isZh = locale === "zh-CN";
  const designerMode = initialDraft?.mode ?? "create";
  const isVersionMode = designerMode === "edit_draft" || designerMode === "new_version";
  const [name, setName] = useState(initialDraft?.name ?? "");
  const [description, setDescription] = useState(initialDraft?.description ?? "");
  const [check, setCheck] = useState<string>();
  const [previewMode, setPreviewMode] = useState(false);
  const [ackBreaking, setAckBreaking] = useState(false);

  const [fields, setFields] = useState<CanvasField[]>(() => {
    if (initialDraft) {
      const hydrated = hydrateCanvasFieldsFromDraft(initialDraft, isZh);
      if (hydrated.length > 0) return hydrated;
    }
    const used = new Set<string>();
    const f1 = createFieldFromDef(PALETTE[2], used, isZh); // Single Audio
    used.add(`${f1.zone}.${f1.fieldKey}`);
    const f2 = createFieldFromDef(PALETTE[6], used, isZh); // Transcript
    used.add(`${f2.zone}.${f2.fieldKey}`);
    const f3 = createFieldFromDef(PALETTE[8], used, isZh); // Choice
    return [f1, f2, f3];
  });
  const design=JSON.stringify({name,description,fields});
  const baseline=useRef(design);
  useUnsavedNavigation(design!==baseline.current,locale);
  const [selectedId, setSelectedId] = useState<string>(() => fields[0]?.id ?? "");
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null);
  const [canvasDragActive, setCanvasDragActive] = useState(false);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  function moveFieldByDelta(id: string, delta: -1 | 1) {
    setFields(prev => {
      const idx = prev.findIndex(f => f.id === id);
      const target = idx + delta;
      if (idx === -1 || target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      const [item] = next.splice(idx, 1);
      next.splice(target, 0, item);
      return next;
    });
  }

  function handleExportJson() {
    const blob = new Blob([JSON.stringify({ name, description, fields }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(name || "cedar-template").toLowerCase().replace(/\s+/g, "-")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function handleImportJson(file: File) {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result ?? "{}")) as {
          name?: string;
          description?: string;
          fields?: CanvasField[];
        };
        if (parsed.name) setName(parsed.name);
        if (typeof parsed.description === "string") setDescription(parsed.description);
        if (Array.isArray(parsed.fields) && parsed.fields.length > 0) {
          setFields(parsed.fields);
          setSelectedId(parsed.fields[0].id);
        }
      } catch {
        // ignore invalid JSON file silently
      }
    };
    reader.readAsText(file);
  }
  const [newOptionText, setNewOptionText] = useState("");

  const selectedField = fields.find(f => f.id === selectedId) ?? null;

  function insertWidget(kind: PaletteWidgetKind, insertAt?: number) {
    const def = PALETTE.find(p => p.kind === kind);
    if (!def) return;
    const used = new Set(fields.map(f => `${f.zone}.${f.fieldKey}`));
    const created = createFieldFromDef(def, used, isZh);
    setFields(prev => {
      if (insertAt === undefined || insertAt < 0 || insertAt >= prev.length) {
        return [...prev, created];
      }
      const next = [...prev];
      next.splice(insertAt, 0, created);
      return next;
    });
    setSelectedId(created.id);
  }

  function moveField(fromId: string, toIndex: number) {
    setFields(prev => {
      const fromIndex = prev.findIndex(f => f.id === fromId);
      if (fromIndex === -1 || fromIndex === toIndex) return prev;
      const next = [...prev];
      const [moved] = next.splice(fromIndex, 1);
      const adjusted = fromIndex < toIndex ? toIndex - 1 : toIndex;
      next.splice(adjusted, 0, moved);
      return next;
    });
  }

  function handlePaletteDragStart(e: DragEvent, kind: PaletteWidgetKind) {
    e.dataTransfer.setData("application/x-cedar-palette", kind);
    e.dataTransfer.effectAllowed = "copy";
  }

  function handleFieldDragStart(e: DragEvent, id: string) {
    e.dataTransfer.setData("application/x-cedar-field", id);
    e.dataTransfer.effectAllowed = "move";
  }

  function handleDropAt(e: DragEvent, index: number) {
    e.preventDefault();
    e.stopPropagation();
    setDragOverIndex(null);
    setCanvasDragActive(false);

    const paletteKind = e.dataTransfer.getData("application/x-cedar-palette") as PaletteWidgetKind;
    if (paletteKind) {
      insertWidget(paletteKind, index);
      return;
    }
    const existingFieldId = e.dataTransfer.getData("application/x-cedar-field");
    if (existingFieldId) {
      moveField(existingFieldId, index);
    }
  }

  function updateSelected(patch: Partial<CanvasField>) {
    if (!selectedField) return;
    setFields(prev => prev.map(f => (f.id === selectedField.id ? { ...f, ...patch } : f)));
  }

  function duplicateField(field: CanvasField) {
    const used = new Set(fields.map(f => `${f.zone}.${f.fieldKey}`));
    let nextKey = `${field.fieldKey}_copy`;
    let seq = 2;
    while (used.has(`${field.zone}.${nextKey}`)) {
      nextKey = `${field.fieldKey}_${seq}`;
      seq += 1;
    }
    const copy: CanvasField = {
      ...field,
      id: `fld-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      fieldKey: nextKey,
      label: `${field.label} (Copy)`,
      options: [...field.options],
    };
    const idx = fields.findIndex(f => f.id === field.id);
    setFields(prev => {
      const next = [...prev];
      next.splice(idx + 1, 0, copy);
      return next;
    });
    setSelectedId(copy.id);
  }

  function deleteField(id: string) {
    setFields(prev => prev.filter(f => f.id !== id));
    if (selectedId === id) {
      const remaining = fields.filter(f => f.id !== id);
      setSelectedId(remaining[0]?.id ?? "");
    }
  }

  async function handleSaveClick() {
    if (!name.trim() || fields.length === 0) return;

    const inputProps: Record<string, Record<string, unknown>> = {};
    const inputReq: string[] = [];
    const annProps: Record<string, Record<string, unknown>> = {};
    const annReq: string[] = [];
    const uiItems: Array<Record<string, unknown>> = [];

    for (const f of fields) {
      const cleanKey = f.fieldKey.trim() || f.id;
      const schemaDef: Record<string, unknown> = { type: f.schemaType };
      if ((f.component === "choice" || f.component === "select") && f.options.length > 0) {
        schemaDef.enum = f.options;
      }
      if (f.component === "multi_choice" && f.options.length > 0) {
        schemaDef.items = { type: "string", enum: f.options };
      }
      if (f.zone === "input") {
        inputProps[cleanKey] = schemaDef;
        if (f.required) inputReq.push(cleanKey);
      } else {
        annProps[cleanKey] = schemaDef;
        if (f.required) annReq.push(cleanKey);
      }

      const item: Record<string, unknown> = {
        key: `${f.zone}_${cleanKey}`,
        component: f.component,
        field: `${f.zone}.${cleanKey}`,
        label: f.label,
      };
      if (f.placeholder.trim()) item.placeholder = f.placeholder.trim();
      if (f.options.length > 0) item.options = f.options;
      if (f.visibleWhenField && f.visibleWhenValue.trim()) {
        item.visible_when = {
          field: f.visibleWhenField,
          op: "eq",
          value: f.visibleWhenValue.trim(),
        };
      }
      uiItems.push(item);
    }

    await onSave({
      name: name.trim(),
      description: description.trim(),
      input_schema: { type: "object", required: inputReq, properties: inputProps },
      annotation_schema: { type: "object", required: annReq, properties: annProps },
      ui_schema: { items: uiItems },
    });
  }

  function renderWidgetPreview(f: CanvasField) {
    if (f.component === "audio") {
      return (
        <div className="flex items-center gap-3 rounded-xl border border-cedar-border bg-cedar-bg px-3.5 py-2.5 text-xs text-cedar-muted">
          <Volume2 className="h-4 w-4 text-cedar-primary" />
          <div className="h-1.5 flex-1 rounded-full bg-[#e2def4] overflow-hidden">
            <div className="h-full w-1/3 rounded-full bg-cedar-primary" />
          </div>
          <span className="font-mono text-[11px]">00:00 / 00:18</span>
        </div>
      );
    }
    if (f.component === "audio_list") {
      return (
        <div className="flex flex-wrap gap-2">
          {["track_a.wav", "track_b.wav"].map(name => (
            <div
              key={name}
              className="flex items-center gap-2 rounded-xl border border-cedar-border bg-cedar-bg px-3 py-1.5 text-xs text-cedar-ink"
            >
              <AudioLines className="h-3.5 w-3.5 text-cedar-primary" />
              <span>{name}</span>
            </div>
          ))}
        </div>
      );
    }
    if (f.component === "image") {
      return (
        <div className="flex h-16 items-center justify-center rounded-xl border border-dashed border-[#d8d4e8] bg-cedar-bg text-xs text-cedar-subtle">
          <ImageIcon className="mr-1.5 h-4 w-4" />
          {isZh ? "图片预览区域" : "Image preview area"}
        </div>
      );
    }
    if (f.component === "transcript") {
      return (
        <TextArea
          rows={2}
          disabled={!previewMode}
          placeholder={f.placeholder || (isZh ? "在此输入转写或长文本..." : "Enter transcript...")}
          className="w-full text-xs"
        />
      );
    }
    if (f.component === "choice" || f.component === "multi_choice") {
      return (
        <div className="flex flex-wrap gap-1.5">
          {(f.options.length > 0 ? f.options : ["option_1", "option_2"]).map(opt => (
            <Chip key={opt} size="sm" variant="soft" color="accent">
              {opt}
            </Chip>
          ))}
        </div>
      );
    }
    if (f.component === "number") {
      return (
        <Input
          type="number"
          disabled={!previewMode}
          placeholder={f.placeholder || "0"}
          className="w-40 text-xs"
        />
      );
    }
    if (f.component === "boolean") {
      return (
        <Switch size="sm" isDisabled={!previewMode}>
          <Switch.Control>
            <Switch.Thumb />
          </Switch.Control>
        </Switch>
      );
    }
    return (
      <Input
        disabled={!previewMode}
        placeholder={f.placeholder || (f.zone === "input" ? (isZh ? "样本展示文本" : "Sample text") : isZh ? "请输入..." : "Enter value...")}
        className="w-full text-xs"
      />
    );
  }

  const inputPalette = PALETTE.filter(p => p.zone === "input");
  const annPalette = PALETTE.filter(p => p.zone === "annotation");

  const breakingChanges: string[] = [];
  if (designerMode === "new_version" && initialDraft) {
    const checkZone = (zone: "input" | "annotation", baseSchema: Record<string, unknown>) => {
      const baseProps = (baseSchema?.properties ?? {}) as Record<string, Record<string, unknown>>;
      const curByKey = new Map(fields.filter(f => f.zone === zone).map(f => [f.fieldKey.trim(), f]));
      for (const [k, def] of Object.entries(baseProps)) {
        const cur = curByKey.get(k);
        if (!cur) {
          breakingChanges.push(
            isZh
              ? `删除了原有 ${zone} 字段「${k}」（可能导致旧数据集或 Runner 找不到该字段）`
              : `Removed existing ${zone} field "${k}" (may break existing datasets or runners)`,
          );
        } else {
          const oldType = String(def?.type ?? "string");
          if (cur.schemaType !== oldType) {
            breakingChanges.push(
              isZh
                ? `修改了 ${zone} 字段「${k}」的数据类型：${oldType} → ${cur.schemaType}`
                : `Changed type of ${zone} field "${k}": ${oldType} -> ${cur.schemaType}`,
            );
          }
        }
      }
      for (const [k, cur] of curByKey.entries()) {
        if (k && !(k in baseProps) && cur.required) {
          breakingChanges.push(
            isZh
              ? `新增了必填 ${zone} 字段「${k}」（历史版本样本缺少该字段，建议设为可选或新建模板）`
              : `Added new required ${zone} field "${k}" (historical samples lack it; consider making it optional or creating a new template)`,
          );
        }
      }
    };
    checkZone("input", initialDraft.input_schema);
    checkZone("annotation", initialDraft.annotation_schema);
  }

  const changes = breakingChanges.join(" ");
  useEffect(() => setCheck(undefined), [fields, isZh]);
  useLocalLinks(useMemo(() => [
    { label: isZh ? "检查字段" : "Check fields", visit: () => {
      const keys = fields.map(f => f.zone + "." + (f.fieldKey.trim() || f.id));
      const duplicates = keys.length - new Set(keys).size;
      const missing = fields.filter(f => ["choice", "select", "multi_choice"].includes(f.component) && !f.options.length).length;
      setCheck(isZh ? `当前画布共 ${keys.length} 个字段，重复 ${duplicates} 个，缺少选项 ${missing} 个。` :
        `${keys.length} fields on the canvas, ${duplicates} duplicates, ${missing} without choices.`);
    }},
    ...(designerMode === "new_version" ? [{ label: isZh ? "对比版本" : "Compare versions",
      visit: () => setCheck(changes || (isZh ? "未发现破坏兼容性的字段变更。" : "No breaking field changes detected.")) }] : []),
    { label: previewMode ? (isZh ? "返回设计" : "Back to design") : (isZh ? "预览模板" : "Preview template"),
      visit: () => setPreviewMode(old => !old) },
  ], [isZh, fields, previewMode, changes, designerMode]));

  return (
    <div className="space-y-4">
      {check && <p role="status" className="break-words text-sm">{check}</p>}
      {/* Designer Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-white px-5 py-3.5 shadow-xs">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[260px]">
          <Button size="sm" variant="secondary" onPress={onCancel}>
            <ArrowLeft className="h-3.5 w-3.5" />
            {isZh ? "返回" : "Back"}
          </Button>
          <Input
            value={name}
            disabled={isVersionMode}
            onChange={e => setName(e.target.value)}
            placeholder={isZh ? "输入模板名称（如：多轨音频质检模板）" : "Template name (e.g. Multi-Audio QA)"}
            className="w-64 font-semibold"
          />
          <Input
            value={description}
            disabled={isVersionMode}
            onChange={e => setDescription(e.target.value)}
            placeholder={isZh ? "简要说明（可选）" : "Short description (optional)"}
            className="w-64"
          />
          {designerMode === "edit_draft" && (
            <Chip size="sm" variant="soft" color="warning">
              {isZh
                ? `编辑草稿 v${initialDraft?.versionNumber ?? 1}`
                : `Editing Draft v${initialDraft?.versionNumber ?? 1}`}
            </Chip>
          )}
          {designerMode === "new_version" && (
            <Chip size="sm" variant="soft" color="accent">
              {isZh
                ? `派生新版本 (基于 v${initialDraft?.versionNumber ?? 1})`
                : `New Version (from v${initialDraft?.versionNumber ?? 1})`}
            </Chip>
          )}
        </div>

        <div className="flex items-center gap-2">
          <input
            ref={importInputRef}
            type="file"
            accept="application/json"
            className="hidden"
            onChange={e => {
              const file = e.target.files?.[0];
              if (file) handleImportJson(file);
              e.target.value = "";
            }}
          />
          <Button size="sm" variant="secondary" onPress={() => importInputRef.current?.click()}>
            <Upload className="h-3.5 w-3.5" />
            {isZh ? "导入" : "Import"}
          </Button>
          <Button size="sm" variant="secondary" isDisabled={fields.length === 0} onPress={handleExportJson}>
            <Download className="h-3.5 w-3.5" />
            {isZh ? "导出" : "Export"}
          </Button>
          <Button
            size="sm"
            variant={previewMode ? "primary" : "secondary"}
            onPress={() => setPreviewMode(prev => !prev)}
          >
            <Eye className="h-3.5 w-3.5" />
            {previewMode ? (isZh ? "返回拖拽设计" : "Back to Design") : isZh ? "预览效果" : "Preview"}
          </Button>
          <Button
            size="sm"
            variant="primary"
            isDisabled={saving || !name.trim() || fields.length === 0 || (breakingChanges.length > 0 && !ackBreaking)}
            onPress={() => void handleSaveClick()}
          >
            <Save className="h-3.5 w-3.5" />
            {saving
              ? isZh
                ? "保存中..."
                : "Saving..."
              : designerMode === "edit_draft"
                ? isZh
                  ? "更新草稿版本"
                  : "Update Draft"
                : designerMode === "new_version"
                  ? isZh
                    ? "保存为新版本草稿"
                    : "Create New Version"
                  : isZh
                    ? "保存模板草稿"
                    : "Save Draft"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {breakingChanges.length > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3.5 text-xs text-amber-950 space-y-2">
          <div className="flex items-center gap-2 font-bold text-amber-900">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
            {isZh
              ? `检测到 ${breakingChanges.length} 项破坏性 Schema 变更（相较于 v${initialDraft?.versionNumber ?? 1}）`
              : `Detected ${breakingChanges.length} breaking schema change(s) compared to v${initialDraft?.versionNumber ?? 1}`}
          </div>
          <ul className="list-disc pl-5 space-y-1 text-amber-900">
            {breakingChanges.map((msg, i) => (
              <li key={i}>{msg}</li>
            ))}
          </ul>
          <label className="flex items-center gap-2 pt-1 font-medium cursor-pointer text-amber-950">
            <input
              type="checkbox"
              checked={ackBreaking}
              onChange={e => setAckBreaking(e.target.checked)}
              className="h-3.5 w-3.5 accent-amber-600 rounded"
            />
            {isZh
              ? "我了解破坏性变更可能影响历史数据/Runner 兼容性，仍确认保存为新版本草稿"
              : "I understand these breaking changes may affect dataset/runner compatibility and confirm saving this new draft version"}
          </label>
        </div>
      )}

      {/* 3-Column Low-Code Drag & Drop Studio */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
        {/* Left: Draggable Component Palette */}
        <div className="lg:col-span-3 rounded-2xl border border-cedar-border bg-white p-4 space-y-4">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-cedar-muted">
              {isZh ? "拖拽控件库" : "Component Palette"}
            </h3>
            <p className="mt-0.5 text-[11px] text-cedar-subtle">
              {isZh ? "按住拖拽到中间画布，或点击添加" : "Drag onto canvas or click to append"}
            </p>
          </div>

          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-cedar-primary">
              {isZh ? "输入样本控件 (Input)" : "Input & Media"}
            </div>
            <div className="space-y-1.5">
              {inputPalette.map(item => (
                <div
                  key={item.kind}
                  draggable
                  onDragStart={e => handlePaletteDragStart(e, item.kind)}
                  onClick={() => insertWidget(item.kind)}
                  className="group flex cursor-grab items-center justify-between rounded-xl border border-cedar-separator bg-cedar-surface-subtle px-3 py-2.5 text-xs font-medium text-cedar-ink transition-all hover:border-cedar-primary hover:bg-cedar-primary-soft/60 active:cursor-grabbing"
                >
                  <span className="flex items-center gap-2">
                    <span className="text-cedar-primary">{item.icon}</span>
                    {isZh ? item.labelZh : item.labelEn}
                  </span>
                  <Plus className="h-3.5 w-3.5 text-cedar-subtle group-hover:text-cedar-primary" />
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-cedar-accent-strong">
              {isZh ? "标注采集控件 (Annotation)" : "Annotation Controls"}
            </div>
            <div className="space-y-1.5">
              {annPalette.map(item => (
                <div
                  key={item.kind}
                  draggable
                  onDragStart={e => handlePaletteDragStart(e, item.kind)}
                  onClick={() => insertWidget(item.kind)}
                  className="group flex cursor-grab items-center justify-between rounded-xl border border-cedar-separator bg-cedar-surface-subtle px-3 py-2.5 text-xs font-medium text-cedar-ink transition-all hover:border-cedar-primary hover:bg-cedar-primary-soft/60 active:cursor-grabbing"
                >
                  <span className="flex items-center gap-2">
                    <span className="text-[#ff6b6b]">{item.icon}</span>
                    {isZh ? item.labelZh : item.labelEn}
                  </span>
                  <Plus className="h-3.5 w-3.5 text-cedar-subtle group-hover:text-cedar-primary" />
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Center: Interactive Dropzone Canvas */}
        <div
          onDragOver={e => {
            e.preventDefault();
            setCanvasDragActive(true);
          }}
          onDragLeave={() => setCanvasDragActive(false)}
          onDrop={e => handleDropAt(e, fields.length)}
          className={`lg:col-span-6 min-h-[540px] rounded-2xl border-2 border-dashed p-5 transition-colors ${
            canvasDragActive
              ? "border-cedar-primary bg-cedar-primary-soft/40"
              : "border-[#dfdceb] bg-white"
          }`}
        >
          <div className="mb-4 flex items-center justify-between">
            <div className="text-xs font-bold uppercase tracking-wider text-cedar-muted">
              {previewMode
                ? isZh
                  ? "实时交互表单预览"
                  : "Live Interactive Preview"
                : isZh
                  ? `可视化标注画布（${fields.length} 个控件）`
                  : `Visual Canvas (${fields.length} widgets)`}
            </div>
            {!previewMode && (
              <span className="text-[11px] text-cedar-subtle">
                {isZh ? "支持拖拽卡片上下排序" : "Drag cards to reorder"}
              </span>
            )}
          </div>

          {fields.length === 0 ? (
            <div className="flex h-80 flex-col items-center justify-center gap-2 rounded-2xl bg-cedar-bg text-center text-sm text-cedar-muted">
              <SlidersHorizontal className="h-7 w-7 text-cedar-primary" />
              <div className="font-semibold text-cedar-ink">
                {isZh ? "画布为空，拖拽左侧控件到此处" : "Drop components here from the left palette"}
              </div>
              <p className="text-xs text-cedar-subtle">
                {isZh ? "支持单音频、多音频轨、转写框、单选/多选与条件联动" : "Supports multi-audio, transcripts, choices, and conditional visibility"}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {fields.map((field, index) => {
                const isSelected = !previewMode && field.id === selectedId;
                const isDropTarget = dragOverIndex === index;
                return (
                  <div
                    key={field.id}
                    draggable={!previewMode}
                    onDragStart={e => handleFieldDragStart(e, field.id)}
                    onDragOver={e => {
                      e.preventDefault();
                      e.stopPropagation();
                      setDragOverIndex(index);
                    }}
                    onDragLeave={() => setDragOverIndex(null)}
                    onDrop={e => handleDropAt(e, index)}
                    onClick={() => !previewMode && setSelectedId(field.id)}
                    className={`rounded-2xl border p-4 transition-all ${
                      isDropTarget
                        ? "border-t-4 border-t-[#6366f1] border-[#c7d2fe] bg-cedar-primary-soft/40"
                        : isSelected
                          ? "border-cedar-primary bg-[#fcfbff] ring-2 ring-cedar-primary/15"
                          : "border-cedar-separator bg-white hover:border-[#c7c2de]"
                    }`}
                  >
                    <div className="mb-2.5 flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        {!previewMode && <GripVertical className="h-4 w-4 shrink-0 cursor-grab text-[#a39eb8]" />}
                        <span className="truncate text-sm font-semibold text-cedar-ink">
                          {field.label}
                          {field.required && <span className="ml-1 text-[#ef4444]">*</span>}
                        </span>
                        <Chip
                          size="sm"
                          variant="soft"
                          color={field.zone === "input" ? "accent" : "warning"}
                        >
                          {field.zone}.{field.fieldKey}
                        </Chip>
                      </div>
                      {!previewMode && (
                        <div className="flex items-center gap-0.5">
                          <Button
                            isIconOnly
                            size="sm"
                            variant="ghost"
                            isDisabled={index === 0}
                            onPress={() => moveFieldByDelta(field.id, -1)}
                            aria-label="Move up"
                          >
                            <ArrowUp className="h-3.5 w-3.5 text-cedar-muted" />
                          </Button>
                          <Button
                            isIconOnly
                            size="sm"
                            variant="ghost"
                            isDisabled={index === fields.length - 1}
                            onPress={() => moveFieldByDelta(field.id, 1)}
                            aria-label="Move down"
                          >
                            <ArrowDown className="h-3.5 w-3.5 text-cedar-muted" />
                          </Button>
                          <Button
                            isIconOnly
                            size="sm"
                            variant="ghost"
                            onPress={() => duplicateField(field)}
                            aria-label="Duplicate"
                          >
                            <Copy className="h-3.5 w-3.5 text-cedar-muted" />
                          </Button>
                          <Button
                            isIconOnly
                            size="sm"
                            variant="ghost"
                            onPress={() => deleteField(field.id)}
                            aria-label="Delete"
                          >
                            <Trash2 className="h-3.5 w-3.5 text-red-500" />
                          </Button>
                        </div>
                      )}
                    </div>
                    {renderWidgetPreview(field)}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Field Property Inspector */}
        <div className="lg:col-span-3 rounded-2xl border border-cedar-border bg-white p-4 space-y-4">
          <h3 className="text-xs font-bold uppercase tracking-wider text-cedar-muted">
            {isZh ? "控件属性配置" : "Widget Properties"}
          </h3>

          {selectedField ? (
            <div className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-semibold text-cedar-muted">{isZh ? "显示标签" : "Display Label"}</label>
                <Input
                  value={selectedField.label}
                  onChange={e => updateSelected({ label: e.target.value })}
                  className="w-full"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold text-cedar-muted">
                  {isZh ? "绑定字段 Key" : "Field Key"}
                </label>
                <Input
                  value={selectedField.fieldKey}
                  onChange={e => updateSelected({ fieldKey: e.target.value.replace(/\s+/g, "_") })}
                  className="w-full font-mono text-xs"
                />
                <div className="text-[11px] text-cedar-subtle">
                  {isZh ? "数据路径：" : "Path: "}
                  <code>
                    {selectedField.zone}.{selectedField.fieldKey}
                  </code>
                </div>
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold text-cedar-muted">{isZh ? "占位提示语" : "Placeholder"}</label>
                <Input
                  value={selectedField.placeholder}
                  onChange={e => updateSelected({ placeholder: e.target.value })}
                  className="w-full"
                />
              </div>

              <div className="flex items-center justify-between rounded-xl border border-cedar-separator px-3 py-2.5">
                <span className="text-xs font-semibold text-cedar-ink">{isZh ? "必填校验" : "Required"}</span>
                <Switch
                  size="sm"
                  isSelected={selectedField.required}
                  onChange={v => updateSelected({ required: v })}
                >
                  <Switch.Control>
                    <Switch.Thumb />
                  </Switch.Control>
                </Switch>
              </div>

              {(selectedField.component === "choice" ||
                selectedField.component === "select" ||
                selectedField.component === "multi_choice") && (
                <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-bg p-3">
                  <div className="text-xs font-semibold text-cedar-muted">{isZh ? "选项列表" : "Options"}</div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedField.options.map(opt => (
                      <Chip key={opt} size="sm" variant="soft" color="accent">
                        {opt}
                        <button
                          type="button"
                          className="ml-1 text-cedar-muted hover:text-red-500"
                          onClick={() =>
                            updateSelected({ options: selectedField.options.filter(o => o !== opt) })
                          }
                        >
                          ×
                        </button>
                      </Chip>
                    ))}
                  </div>
                  <div className="flex gap-1.5">
                    <Input
                      value={newOptionText}
                      onChange={e => setNewOptionText(e.target.value)}
                      placeholder={isZh ? "新增选项..." : "Add option..."}
                      className="flex-1 text-xs"
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      isDisabled={!newOptionText.trim()}
                      onPress={() => {
                        const val = newOptionText.trim();
                        if (!selectedField.options.includes(val)) {
                          updateSelected({ options: [...selectedField.options, val] });
                        }
                        setNewOptionText("");
                      }}
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              )}

              <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-bg p-3">
                <div className="text-xs font-semibold text-cedar-muted">
                  {isZh ? "条件显示联动（可选）" : "Conditional Visibility (optional)"}
                </div>
                <CedarSelect
                  ariaLabel={isZh ? "条件显示联动" : "Conditional Visibility"}
                  size="sm"
                  className="w-full"
                  value={selectedField.visibleWhenField}
                  onChange={visibleWhenField => updateSelected({ visibleWhenField })}
                  placeholder={isZh ? "始终显示" : "Always visible"}
                  options={fields
                    .filter(f => f.id !== selectedField.id)
                    .map(f => ({
                      value: `${f.zone}.${f.fieldKey}`,
                      label: `${isZh ? "当 " : "When "}${f.label} (${f.zone}.${f.fieldKey})`,
                    }))}
                />
                {selectedField.visibleWhenField && (
                  <Input
                    value={selectedField.visibleWhenValue}
                    onChange={e => updateSelected({ visibleWhenValue: e.target.value })}
                    placeholder={isZh ? "等于该值时显示..." : "Equals value..."}
                    className="w-full text-xs"
                  />
                )}
              </div>
            </div>
          ) : (
            <p className="text-xs text-cedar-subtle py-6 text-center">
              {isZh ? "点击中间画布上的任意控件进行属性配置。" : "Select a widget on the canvas to edit its properties."}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
