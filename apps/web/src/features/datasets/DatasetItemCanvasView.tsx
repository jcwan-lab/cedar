import { useEffect, useMemo, useState } from "react";
import { Button, Chip } from "@heroui/react";
import { ArrowLeft, Eye, Lock, Pencil, RefreshCw, Save } from "lucide-react";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { fetchDatasetItems, saveDatasetItemDraftApi } from "../../core/api/datasets";
import type { Locale } from "../../core/enums";
import type { DatasetItemDetail, DatasetSummary } from "../../core/types/datasets";
import type { DialogueGraph } from "../../core/types/dialogue";
import type { TemplateItem } from "../../core/types/templates";
import { DialogueGraphEditor } from "../dialogue/DialogueGraphEditor";
import {
  AnnotationFormFields,
  serializeAnnotationPayload,
  type SchemaPropertyDef,
  type UiSchemaItem,
} from "../tasks/AnnotationFormFields";

interface DatasetItemCanvasViewProps {
  workspaceId: string;
  dataset: DatasetSummary;
  item: DatasetItemDetail;
  template: TemplateItem | null;
  locale: Locale;
  onBack: () => void;
  onItemUpdated: (updated: DatasetItemDetail) => void;
}

function isDialogueGraphPayload(payload: Record<string, unknown>): payload is Record<string, unknown> & DialogueGraph {
  return Array.isArray(payload.nodes) && Array.isArray(payload.edges) && typeof payload.schema_version === "number";
}

function hydrateFormValues(
  annotationSchema: Record<string, unknown>,
  initial: Record<string, unknown>,
): { values: Record<string, unknown>; rawJsonTexts: Record<string, string> } {
  const props = (annotationSchema?.properties ?? {}) as Record<string, SchemaPropertyDef>;
  const values: Record<string, unknown> = {};
  const rawJsonTexts: Record<string, string> = {};

  for (const [k, def] of Object.entries(props)) {
    const existing = initial[k];
    if (existing !== undefined) {
      values[k] = existing;
      if (def.type === "object" || (def.type === "array" && !def.items?.enum && !def.enum)) {
        rawJsonTexts[k] = typeof existing === "string" ? existing : JSON.stringify(existing, null, 2);
      }
    } else if (def.type === "boolean") {
      values[k] = false;
    } else if (def.type === "array") {
      values[k] = [];
    } else {
      values[k] = "";
    }
  }
  for (const [k, v] of Object.entries(initial)) {
    if (!(k in values)) {
      values[k] = v;
      if (v && typeof v === "object") {
        rawJsonTexts[k] = JSON.stringify(v, null, 2);
      }
    }
  }
  return { values, rawJsonTexts };
}

export function DatasetItemCanvasView({
  workspaceId,
  dataset,
  item,
  template,
  locale,
  onBack,
  onItemUpdated,
}: DatasetItemCanvasViewProps) {
  const isZh = locale === "zh-CN";
  const isPublished = item.status === "published";

  const activeTemplateVersion = useMemo(() => {
    if (!template || template.versions.length === 0) return null;
    const published = template.versions.filter(v => v.status === "published").sort((a, b) => b.version - a.version);
    return published[0] ?? template.versions[0];
  }, [template]);

  const annotationSchema = useMemo(
    () => (activeTemplateVersion?.annotation_schema ?? {}) as Record<string, unknown>,
    [activeTemplateVersion],
  );

  const uiItems = useMemo(() => {
    const raw = (activeTemplateVersion?.ui_schema as Record<string, unknown> | undefined)?.items;
    if (!Array.isArray(raw)) return [] as UiSchemaItem[];
    return raw
      .filter((x): x is Record<string, unknown> => Boolean(x) && typeof x === "object")
      .map(x => ({
        key: typeof x.key === "string" ? x.key : undefined,
        field:
          typeof x.field === "string"
            ? x.field
            : x.zone === "annotation" && typeof x.key === "string"
              ? `annotation.${x.key}`
              : undefined,
        component: typeof x.component === "string" ? x.component : undefined,
        label: typeof x.label === "string" ? x.label : undefined,
        placeholder: typeof x.placeholder === "string" ? x.placeholder : undefined,
        options: Array.isArray(x.options) ? x.options.map(String) : undefined,
      }));
  }, [activeTemplateVersion]);

  const initialGraph = useMemo(() => {
    const nested = item.annotation_payload?.graph;
    if (nested && typeof nested === "object" && isDialogueGraphPayload(nested as Record<string, unknown>)) {
      return nested as DialogueGraph;
    }
    if (isDialogueGraphPayload(item.annotation_payload)) {
      return item.annotation_payload;
    }
    return null;
  }, [item.annotation_payload]);

  const [graphValue, setGraphValue] = useState<DialogueGraph | null>(initialGraph);
  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [rawJsonTexts, setRawJsonTexts] = useState<Record<string, string>>({});
  const [jsonErrors, setJsonErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setGraphValue(initialGraph);
    const { values, rawJsonTexts: rawTexts } = hydrateFormValues(annotationSchema, item.annotation_payload);
    setFormValues(values);
    setRawJsonTexts(rawTexts);
    setJsonErrors({});
  }, [item.source_item_id, item.draft_version, item.annotation_payload, annotationSchema, initialGraph]);

  async function handleSaveDraft() {
    if (isPublished) return;
    setError(null);
    setNotice(null);

    let payloadToSave: Record<string, unknown>;
    if (graphValue) {
      payloadToSave = { graph: graphValue };
    } else {
      const { payload, errors } = serializeAnnotationPayload(annotationSchema, formValues, rawJsonTexts, uiItems);
      if (Object.keys(errors).length > 0) {
        setJsonErrors(errors);
        setError(isZh ? "请先修正表单中的格式错误" : "Please fix validation errors in the form before saving");
        return;
      }
      payloadToSave = payload;
    }

    setSaving(true);
    const reqId = `ds-canvas-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const res = await saveDatasetItemDraftApi(
      workspaceId,
      dataset.id,
      item.source_item_id,
      payloadToSave,
      item.draft_version,
      reqId,
    );
    setSaving(false);

    if (!res.ok) {
      if (res.status === 409) {
        setError(
          isZh
            ? "并发冲突 (409)：该条草稿已被其他标签页或成员修改，请点击「刷新最新」后再保存。"
            : "Concurrency conflict (409): this draft was updated elsewhere. Click Reload Latest to sync.",
        );
      } else {
        setError(res.error?.message ?? "Failed to save draft");
      }
      return;
    }

    const updated: DatasetItemDetail = {
      ...item,
      annotation_payload: res.data.payload,
      draft_version: res.data.version,
      draft_updated_at: res.data.updated_at,
    };
    onItemUpdated(updated);
    setNotice(
      isZh
        ? `草稿已保存（draft v${res.data.version} · 受乐观锁并发保护）`
        : `Draft saved (draft v${res.data.version} · concurrency-protected)`,
    );
  }

  async function handleReload() {
    setReloading(true);
    setError(null);
    const res = await fetchDatasetItems(workspaceId, dataset.id);
    setReloading(false);
    if (res.ok) {
      const latest = res.data.find(i => i.source_item_id === item.source_item_id);
      if (latest) {
        onItemUpdated(latest);
        setNotice(isZh ? "已同步服务端最新版本" : "Synced latest version from server");
      }
    } else {
      setError(res.error?.message ?? "Failed to reload item");
    }
  }

  return (
    <div className="space-y-5">
      {/* Top Canvas Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cedar-border bg-cedar-surface px-5 py-3.5 shadow-xs">
        <div className="flex items-center gap-3 min-w-0">
          <Button size="sm" variant="secondary" onPress={onBack}>
            <ArrowLeft className="h-4 w-4" />
            {isZh ? "返回数据集目录" : "Back to Dataset"}
          </Button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              {isPublished ? (
                <Eye className="h-4 w-4 shrink-0 text-emerald-600" />
              ) : (
                <Pencil className="h-4 w-4 shrink-0 text-cedar-primary" />
              )}
              <h1 className="truncate font-mono text-sm font-bold text-cedar-ink">{item.stable_sample_key}</h1>
              {isPublished ? (
                <Chip size="sm" variant="soft" color="success">
                  <Lock className="mr-1 inline h-3 w-3" />
                  {isZh
                    ? `已发布 ${item.published_version_label ?? ""} · 只读画布`
                    : `Published ${item.published_version_label ?? ""} · Read-Only Canvas`}
                </Chip>
              ) : (
                <Chip size="sm" variant="soft" color="warning">
                  {isZh
                    ? `草稿可编辑 · draft v${item.draft_version}`
                    : `Editable Draft · draft v${item.draft_version}`}
                </Chip>
              )}
              {template && (
                <Chip size="sm" variant="soft">
                  {template.name}
                </Chip>
              )}
            </div>
            <p className="mt-0.5 text-xs text-cedar-muted">
              {dataset.name}
              {dataset.language ? ` · ${dataset.language}` : ""}
              {isPublished
                ? isZh
                  ? " · 该样本已冻结发布，禁止原地修改"
                  : " · Frozen in published version, strictly read-only"
                : isZh
                  ? " · 草稿保存受行锁与乐观版本锁保护"
                  : " · Draft saves protected by row lock & optimistic CAS"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" isDisabled={reloading} onPress={() => void handleReload()}>
            <RefreshCw className={`h-3.5 w-3.5 ${reloading ? "animate-spin" : ""}`} />
            {isZh ? "刷新最新" : "Reload"}
          </Button>
          {!isPublished && (
            <Button size="sm" variant="primary" isDisabled={saving} onPress={() => void handleSaveDraft()}>
              <Save className="h-3.5 w-3.5" />
              {saving ? (isZh ? "保存中..." : "Saving...") : isZh ? "保存草稿" : "Save Draft"}
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {/* Full-Page Annotation Canvas: Full-Width Tree Graph Canvas for dialogue_graph, Split-Pane for form */}
      {graphValue ? (
        <div className="rounded-2xl border border-cedar-border bg-cedar-surface p-4 space-y-3 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cedar-separator pb-3">
            <span className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
              {isPublished
                ? isZh ? "树形对话图画布（已发布只读）" : "Tree-Node Dialogue Graph Canvas (Published Read-Only)"
                : isZh ? "树形对话图画布（草稿可编辑）" : "Tree-Node Dialogue Graph Canvas (Editable Draft)"}
            </span>
            {activeTemplateVersion && (
              <Chip size="sm" variant="soft" color="accent">
                {activeTemplateVersion.renderer_key} · v{activeTemplateVersion.version}
              </Chip>
            )}
          </div>
          <DialogueGraphEditor
            graph={graphValue}
            onChange={next => {
              if (!isPublished) setGraphValue(next);
            }}
            locale={locale}
            readOnly={isPublished}
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left: Input Material Canvas (Audio Players, Images, Prompts, Context) */}
          <div className="lg:col-span-5 rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-cedar-separator pb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                {isZh ? "输入材料 (Input Materials)" : "Input Materials"}
              </span>
              <Chip size="sm" variant="soft">{isZh ? "只读输入" : "Read-Only"}</Chip>
            </div>
            <StructuredFields data={item.input_payload} />
          </div>

          {/* Right: Real Template-Driven Annotation Canvas */}
          <div className="lg:col-span-7 rounded-2xl border border-cedar-border bg-cedar-surface p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-cedar-separator pb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                {isPublished
                  ? isZh ? "标注画布（已发布只读）" : "Annotation Canvas (Published Read-Only)"
                  : isZh ? "标注画布（草稿可编辑）" : "Annotation Canvas (Editable Draft)"}
              </span>
              {activeTemplateVersion && (
                <Chip size="sm" variant="soft" color="accent">
                  {activeTemplateVersion.renderer_key} · v{activeTemplateVersion.version}
                </Chip>
              )}
            </div>

            <AnnotationFormFields
              annotationSchema={annotationSchema}
              uiItems={uiItems}
              values={formValues}
              rawJsonTexts={rawJsonTexts}
              jsonErrors={jsonErrors}
              readOnly={isPublished}
              locale={locale}
              onValueChange={(k, v) => {
                if (isPublished) return;
                setFormValues(prev => ({ ...prev, [k]: v }));
              }}
              onJsonTextChange={(k, text, parsed, err) => {
                if (isPublished) return;
                setRawJsonTexts(prev => ({ ...prev, [k]: text }));
                setJsonErrors(prev => {
                  const next = { ...prev };
                  if (err) next[k] = err;
                  else delete next[k];
                  return next;
                });
                if (parsed !== undefined) {
                  setFormValues(prev => ({ ...prev, [k]: parsed }));
                }
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
