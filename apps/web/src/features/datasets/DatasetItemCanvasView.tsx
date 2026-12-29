import { useUnsavedNavigation } from "../../core/navigation/useUnsavedNavigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Chip } from "@heroui/react";
import { ArrowLeft, Eye, Lock, Pencil, RefreshCw, Save, ShieldAlert } from "lucide-react";
import { DatasetAnswerReview } from "./DatasetAnswerReview";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { fetchDatasetItem, saveDatasetItemDraftApi } from "../../core/api/datasets";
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
  versionId: string | null;
  item: DatasetItemDetail;
  template: TemplateItem | null;
  locale: Locale;
  editorSource?: string;
  onBack: () => void;
  onItemUpdated: (updated: DatasetItemDetail) => void;
}

interface DraftMutexRecord {
  holderId: string;
  source: string;
  heartbeatAt: number;
}

const MUTEX_TTL_MS = 20_000;
const MUTEX_HEARTBEAT_MS = 5_000;

function readMutexRecord(key: string): DraftMutexRecord | null {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<DraftMutexRecord>;
    if (!parsed.holderId || typeof parsed.heartbeatAt !== "number") return null;
    if (Date.now() - parsed.heartbeatAt > MUTEX_TTL_MS) return null;
    return {
      holderId: parsed.holderId,
      source: parsed.source ?? "Another editor",
      heartbeatAt: parsed.heartbeatAt,
    };
  } catch {
    return null;
  }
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
  versionId,
  item,
  template,
  locale,
  editorSource,
  onBack,
  onItemUpdated,
}: DatasetItemCanvasViewProps) {
  const isZh = locale === "zh-CN";
  const [unsaved,setUnsaved]=useState(false);
  useUnsavedNavigation(unsaved,locale);
  const isPublished = item.status === "published";
  const holderIdRef = useRef(`editor-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
  const mutexKey = `cedar:draft-mutex:${workspaceId}:${dataset.id}:${item.source_item_id}`;
  const sourceLabel = editorSource ?? (isZh ? "独立标签页画布" : "Canvas Tab");
  const [mutexConflict, setMutexConflict] = useState<DraftMutexRecord | null>(null);
  const effectiveReadOnly = isPublished || Boolean(mutexConflict);

  const tryAcquireMutex = useCallback(
    (force = false): boolean => {
      if (isPublished) return false;
      const existing = readMutexRecord(mutexKey);
      if (existing && existing.holderId !== holderIdRef.current && !force) {
        setMutexConflict(existing);
        return false;
      }
      const next: DraftMutexRecord = {
        holderId: holderIdRef.current,
        source: sourceLabel,
        heartbeatAt: Date.now(),
      };
      try {
        window.localStorage.setItem(mutexKey, JSON.stringify(next));
      } catch {
        // Ignore storage quota errors
      }
      setMutexConflict(null);
      return true;
    },
    [isPublished, mutexKey, sourceLabel],
  );

  useEffect(() => {
    if (isPublished) {
      setMutexConflict(null);
      return;
    }
    const holderId = holderIdRef.current;
    tryAcquireMutex(false);

    const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel(mutexKey) : null;
    if (channel && !readMutexRecord(mutexKey)) {
      channel.postMessage({ type: "sync" });
    }

    const heartbeat = window.setInterval(() => {
      const current = readMutexRecord(mutexKey);
      if (current && current.holderId !== holderId) {
        setMutexConflict(current);
      } else {
        try {
          window.localStorage.setItem(
            mutexKey,
            JSON.stringify({ holderId, source: sourceLabel, heartbeatAt: Date.now() }),
          );
        } catch {
          // Ignore storage quota errors
        }
        setMutexConflict(null);
      }
    }, MUTEX_HEARTBEAT_MS);

    function handleStorage(e: StorageEvent) {
      if (e.key !== mutexKey) return;
      const current = readMutexRecord(mutexKey);
      if (current && current.holderId !== holderId) {
        setMutexConflict(current);
      } else if (!current) {
        tryAcquireMutex(false);
      }
    }

    function releaseLock() {
      try {
        const current = readMutexRecord(mutexKey);
        if (current?.holderId === holderId) {
          window.localStorage.removeItem(mutexKey);
          channel?.postMessage({ type: "released" });
        }
      } catch {
        // Ignore
      }
    }

    if (channel) {
      channel.onmessage = () => {
        const current = readMutexRecord(mutexKey);
        if (current && current.holderId !== holderId) {
          setMutexConflict(current);
        } else if (!current) {
          tryAcquireMutex(false);
        }
      };
    }

    window.addEventListener("storage", handleStorage);
    window.addEventListener("beforeunload", releaseLock);
    return () => {
      window.clearInterval(heartbeat);
      window.removeEventListener("storage", handleStorage);
      window.removeEventListener("beforeunload", releaseLock);
      releaseLock();
      channel?.close();
    };
  }, [isPublished, mutexKey, sourceLabel, tryAcquireMutex]);

  const activeTemplateVersion = template?.versions.find(v => v.id === item.template_version_id);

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
    if (effectiveReadOnly || !activeTemplateVersion) return;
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
    try {
      const reqId = `ds-canvas-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await saveDatasetItemDraftApi(
        workspaceId,
        dataset.id,
        item.source_item_id,
        payloadToSave,
        item.draft_version,
        reqId,
        item.accepted_revision_id,
      );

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

      await handleReload(isZh ? "草稿已保存。修改的答案须验收后才能发布。" : "Draft saved. Changed answers require acceptance before publication.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleReload(message?: string) {
    setReloading(true);
    setError(null);
    try {
      const res = await fetchDatasetItem(workspaceId, dataset.id, item.source_item_id, versionId);
      if (!res.ok) throw new Error(res.error?.message ?? "Failed to reload item");
      onItemUpdated(res.data);
      setUnsaved(false);
      setNotice(message ?? (isZh ? "已同步服务端最新版本" : "Synced latest version from server"));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setReloading(false);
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
                  {template.name} · {isZh ? "标注模板" : "Template"} v{activeTemplateVersion?.version ?? "?"}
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
            <Button size="sm" variant="primary" isDisabled={saving || reloading || !activeTemplateVersion || Boolean(mutexConflict)} onPress={() => void handleSaveDraft()}>
              <Save className="h-3.5 w-3.5" />
              {saving ? (isZh ? "保存中..." : "Saving...") : isZh ? "保存并送验" : "Save for acceptance"}
            </Button>
          )}
        </div>
      </div>

      {mutexConflict && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-600" />
            <span>
              {isZh
                ? `互斥锁保护中：该样本草稿正在「${mutexConflict.source}」中编辑，当前已锁定为只读以防止并发覆盖。`
                : `Mutex Lock Active: this draft item is currently being edited in "${mutexConflict.source}". Locked read-only to prevent overwriting.`}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                tryAcquireMutex(false);
                void handleReload();
              }}
            >
              {isZh ? "重试获取锁" : "Retry Lock"}
            </Button>
            <Button
              size="sm"
              variant="primary"
              onPress={async () => {
                tryAcquireMutex(true);
                await handleReload(isZh ? "已接管编辑锁并同步最新草稿" : "Took over edit lock and synced latest draft");
              }}
            >
              {isZh ? "接管编辑锁" : "Take Over Lock"}
            </Button>
          </div>
        </div>
      )}

      {!activeTemplateVersion && <p role="alert">{isZh ? "无法加载样本原始模板，编辑已暂停。" : "The original template is unavailable. Editing is paused."}</p>}
      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {item.review && !isPublished && (
        <DatasetAnswerReview key={item.review.draft_version_id} item={item} workspaceId={workspaceId}
          datasetId={dataset.id} locale={locale} onDecision={handleReload} />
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
              if (!effectiveReadOnly) { setUnsaved(true); setGraphValue(next); }
            }}
            locale={locale}
            readOnly={effectiveReadOnly || !activeTemplateVersion}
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
              readOnly={effectiveReadOnly || !activeTemplateVersion}
              locale={locale}
              onValueChange={(k, v) => {
                if (effectiveReadOnly || !activeTemplateVersion) return;
                setUnsaved(true);
                setFormValues(prev => ({ ...prev, [k]: v }));
              }}
              onJsonTextChange={(k, text, parsed, err) => {
                if (effectiveReadOnly || !activeTemplateVersion) return;
                setUnsaved(true);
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
