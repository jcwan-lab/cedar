import { useRef, useState } from "react";
import { Button, Chip, Input, TextArea } from "@heroui/react";
import {
  CheckCircle2,
  Eye,
  FileJson,
  FileSpreadsheet,
  GitBranch,
  Loader2,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import { ModalDialog } from "../../components/ModalSheet";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import {
  importBatchSamplesApi,
  importDialoguePackageApi,
  importMappedPreannotationsApi,
  uploadWorkspaceObjectApi,
} from "../../core/api/workflow";
import type { Locale } from "../../core/enums";
import type {
  ImportedPreannotationItem,
  SourceItemInput,
  UploadedStorageObject,
} from "../../core/types/workflow";

interface BatchImportModalProps {
  open: boolean;
  workspaceId: string;
  batchId: string;
  batchName: string;
  locale: Locale;
  onClose: () => void;
  onImported: (summary: string) => void;
}

type ImportTab = "mapped" | "json" | "dialogue";
type MappingOp = "direct" | "bind_media" | "split_media" | "split" | "scale" | "parse_json";

interface MappingRow {
  targetField: string;
  sourceCol: string;
  op: MappingOp;
  param: string;
}

function buildMappingObject(rows: MappingRow[]): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const row of rows) {
    const target = row.targetField.trim();
    const source = row.sourceCol.trim();
    if (!target || !source) continue;
    if (row.op === "direct") {
      out[target] = source;
    } else if (row.op === "bind_media") {
      out[target] = { source, op: "bind_media" };
    } else if (row.op === "split_media") {
      out[target] = { source, op: "split", delimiter: row.param || "|", bind_media: true };
    } else if (row.op === "split") {
      out[target] = { source, op: "split", delimiter: row.param || "|" };
    } else if (row.op === "scale") {
      out[target] = { source, op: "scale", factor: Number(row.param || 1) };
    } else if (row.op === "parse_json") {
      out[target] = { source, op: "parse_json" };
    }
  }
  return out;
}

function formatErrorDetails(details: unknown): string | null {
  if (!Array.isArray(details) || details.length === 0) return null;
  return details
    .slice(0, 6)
    .map(item => {
      if (item && typeof item === "object") {
        const rec = item as Record<string, unknown>;
        const prefix = rec.row ? `Row ${String(rec.row)} (${String(rec.sample_key ?? "")})` : "";
        return `${prefix} ${String(rec.path ?? "")}: ${String(rec.message ?? "")}`.trim();
      }
      return String(item);
    })
    .join(" | ");
}

export function BatchImportModal({
  open,
  workspaceId,
  batchId,
  batchName,
  locale,
  onClose,
  onImported,
}: BatchImportModalProps) {
  const isZh = locale === "zh-CN";
  const [tab, setTab] = useState<ImportTab>("mapped");
  const [busy, setBusy] = useState(false);
  const [uploadingMedia, setUploadingMedia] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Tab 1: JSONL / CSV mapped pre-annotations + media upload
  const [fileFormat, setFileFormat] = useState<"jsonl" | "csv">("jsonl");
  const [sampleKeyField, setSampleKeyField] = useState("sample_key");
  const [mappedContent, setMappedContent] = useState("");
  const [inputRows, setInputRows] = useState<MappingRow[]>([
    { targetField: "prompt", sourceCol: "prompt", op: "direct", param: "" },
  ]);
  const [annRows, setAnnRows] = useState<MappingRow[]>([]);
  const [mediaAssets, setMediaAssets] = useState<
    Record<string, UploadedStorageObject & { filename: string }>
  >({});
  const [previewItems, setPreviewItems] = useState<ImportedPreannotationItem[] | null>(null);

  // Tab 2: Direct JSON samples
  const [directJson, setDirectJson] = useState("");

  // Tab 3: Dialogue package
  const [dialogueMode, setDialogueMode] = useState<"full_package" | "openai_jsonl">("full_package");
  const [dialogueContent, setDialogueContent] = useState("");

  const metaFileInputRef = useRef<HTMLInputElement | null>(null);
  const mediaFileInputRef = useRef<HTMLInputElement | null>(null);
  const jsonFileInputRef = useRef<HTMLInputElement | null>(null);
  const dialogueFileInputRef = useRef<HTMLInputElement | null>(null);

  function resetFeedback() {
    setError(null);
    setPreviewItems(null);
  }

  async function handleUploadMediaFiles(files: FileList | null) {
    if (!files || files.length === 0) return;
    setError(null);
    setUploadingMedia(true);
    const nextAssets: Record<string, UploadedStorageObject & { filename: string }> = {
      ...mediaAssets,
    };
    for (const file of Array.from(files)) {
      const objectKey = `batches/${batchId}/media/${file.name}`;
      const res = await uploadWorkspaceObjectApi(workspaceId, objectKey, file);
      if (!res.ok) {
        setError(res.error?.message ?? `Failed to upload ${file.name}`);
        setUploadingMedia(false);
        return;
      }
      nextAssets[file.name] = {
        ...res.data,
        filename: file.name,
      };
    }
    setMediaAssets(nextAssets);
    setUploadingMedia(false);
  }

  function readTextFile(file: File, onLoad: (text: string) => void) {
    const reader = new FileReader();
    reader.onload = () => onLoad(String(reader.result ?? ""));
    reader.readAsText(file);
  }

  async function handleMappedImport(previewOnly: boolean) {
    if (!mappedContent.trim()) {
      setError(isZh ? "请先上传或粘贴 JSONL / CSV 内容。" : "Please upload or paste JSONL / CSV content.");
      return;
    }
    if (!sampleKeyField.trim()) {
      setError(isZh ? "请填写样本唯一键列名（sample_key_field）。" : "Sample key field is required.");
      return;
    }
    setError(null);
    setBusy(true);
    const mediaPayload: Record<string, Record<string, unknown>> = {};
    for (const [fname, meta] of Object.entries(mediaAssets)) {
      mediaPayload[fname] = {
        filename: meta.filename,
        bucket: meta.bucket,
        storage_key: meta.storage_key,
        sha256: meta.sha256,
        size: meta.size,
        content_type: meta.content_type,
        download_url: meta.download_url,
      };
    }
    const res = await importMappedPreannotationsApi(workspaceId, batchId, {
      file_format: fileFormat,
      content: mappedContent,
      sample_key_field: sampleKeyField.trim(),
      input_mapping: buildMappingObject(inputRows),
      annotation_mapping: buildMappingObject(annRows),
      media_assets: mediaPayload,
      preview_only: previewOnly,
    });
    setBusy(false);
    if (!res.ok) {
      const detailText = formatErrorDetails(res.error?.details);
      setError(
        detailText
          ? `${res.error?.message ?? "Import failed"}: ${detailText}`
          : res.error?.message ?? "Import failed",
      );
      return;
    }
    if (previewOnly) {
      setPreviewItems(res.data);
      return;
    }
    onImported(
      isZh
        ? `已成功向批次「${batchName}」导入 ${res.data.length} 条映射样本。`
        : `Imported ${res.data.length} mapped sample(s) into "${batchName}".`,
    );
    onClose();
  }

  async function handleDirectJsonImport() {
    setError(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(directJson);
    } catch {
      setError(isZh ? "JSON 语法无效，请输入合法的样本数组。" : "Invalid JSON syntax. Provide a JSON array of samples.");
      return;
    }
    const rawList = Array.isArray(parsed)
      ? parsed
      : parsed && typeof parsed === "object" && Array.isArray((parsed as Record<string, unknown>).samples)
        ? ((parsed as Record<string, unknown>).samples as unknown[])
        : null;
    if (!rawList || rawList.length === 0) {
      setError(
        isZh
          ? "请输入非空的样本数组（每项包含 stable_sample_key 与 input_payload）。"
          : "Provide a non-empty array of samples ({ stable_sample_key, input_payload }).",
      );
      return;
    }

    const samples: SourceItemInput[] = [];
    for (let i = 0; i < rawList.length; i += 1) {
      const entry = rawList[i];
      if (!entry || typeof entry !== "object") {
        setError(`Row ${i + 1}: must be an object`);
        return;
      }
      const rec = entry as Record<string, unknown>;
      const key = typeof rec.stable_sample_key === "string" ? rec.stable_sample_key.trim() : "";
      const payload =
        rec.input_payload && typeof rec.input_payload === "object" && !Array.isArray(rec.input_payload)
          ? (rec.input_payload as Record<string, unknown>)
          : null;
      if (!key || !payload) {
        setError(
          isZh
            ? `第 ${i + 1} 条缺少 stable_sample_key 或对象类型的 input_payload。`
            : `Row ${i + 1} requires stable_sample_key and object input_payload.`,
        );
        return;
      }
      samples.push({
        stable_sample_key: key,
        input_payload: payload,
        priority: typeof rec.priority === "number" ? rec.priority : 0,
      });
    }

    setBusy(true);
    const res = await importBatchSamplesApi(workspaceId, batchId, samples);
    setBusy(false);
    if (!res.ok) {
      const detailText = formatErrorDetails(res.error?.details);
      setError(
        detailText
          ? `${res.error?.message ?? "Import failed"}: ${detailText}`
          : res.error?.message ?? "Import failed",
      );
      return;
    }
    onImported(
      isZh
        ? `已向批次「${batchName}」直接导入 ${res.data.length} 条样本。`
        : `Imported ${res.data.length} JSON sample(s) into "${batchName}".`,
    );
    onClose();
  }

  async function handleDialogueImport() {
    if (!dialogueContent.trim()) {
      setError(isZh ? "请上传或粘贴对话包内容。" : "Please upload or paste dialogue package content.");
      return;
    }
    setError(null);
    setBusy(true);
    const res = await importDialoguePackageApi(workspaceId, batchId, {
      mode: dialogueMode,
      content: dialogueContent,
    });
    setBusy(false);
    if (!res.ok) {
      const detailText = formatErrorDetails(res.error?.details);
      setError(
        detailText
          ? `${res.error?.message ?? "Dialogue import failed"}: ${detailText}`
          : res.error?.message ?? "Dialogue import failed",
      );
      return;
    }
    onImported(
      isZh
        ? `已向批次「${batchName}」导入 ${res.data.length} 条对话图样本。`
        : `Imported ${res.data.length} dialogue graph item(s) into "${batchName}".`,
    );
    onClose();
  }

  function renderMappingEditor(
    title: string,
    rows: MappingRow[],
    setRows: React.Dispatch<React.SetStateAction<MappingRow[]>>,
  ) {
    return (
      <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-bg p-3.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-cedar-ink">{title}</span>
          <Button
            size="sm"
            variant="secondary"
            onPress={() =>
              setRows(prev => [...prev, { targetField: "", sourceCol: "", op: "direct", param: "" }])
            }
          >
            <Plus className="h-3.5 w-3.5" />
            {isZh ? "添加映射" : "Add Field"}
          </Button>
        </div>
        {rows.length === 0 ? (
          <div className="text-[11px] text-cedar-subtle">
            {isZh ? "未配置映射字段（可选）" : "No mapping rules configured (optional)"}
          </div>
        ) : (
          <div className="space-y-2">
            {rows.map((row, idx) => (
              <div key={idx} className="grid grid-cols-12 items-center gap-2">
                <Input
                  className="col-span-3"
                  placeholder={isZh ? "模板字段" : "Target field"}
                  value={row.targetField}
                  onChange={e =>
                    setRows(prev =>
                      prev.map((r, i) => (i === idx ? { ...r, targetField: e.target.value } : r)),
                    )
                  }
                />
                <Input
                  className="col-span-3"
                  placeholder={isZh ? "源列名" : "Source col"}
                  value={row.sourceCol}
                  onChange={e =>
                    setRows(prev =>
                      prev.map((r, i) => (i === idx ? { ...r, sourceCol: e.target.value } : r)),
                    )
                  }
                />
                <CedarSelect
                  size="sm"
                  className="col-span-3 w-full"
                  value={row.op}
                  onChange={val =>
                    setRows(prev =>
                      prev.map((r, i) => (i === idx ? { ...r, op: val as MappingOp } : r)),
                    )
                  }
                  options={[
                    { value: "direct", label: isZh ? "直传" : "Direct" },
                    { value: "bind_media", label: isZh ? "绑定单媒体" : "Bind Media" },
                    { value: "split_media", label: isZh ? "拆分多音频" : "Split Media" },
                    { value: "split", label: isZh ? "拆分数组" : "Split List" },
                    { value: "scale", label: isZh ? "数值缩放" : "Scale" },
                    { value: "parse_json", label: "Parse JSON" },
                  ]}
                />
                <Input
                  className="col-span-2"
                  placeholder={
                    row.op === "split" || row.op === "split_media"
                      ? "|"
                      : row.op === "scale"
                        ? "0.001"
                        : "—"
                  }
                  disabled={row.op === "direct" || row.op === "bind_media" || row.op === "parse_json"}
                  value={row.param}
                  onChange={e =>
                    setRows(prev =>
                      prev.map((r, i) => (i === idx ? { ...r, param: e.target.value } : r)),
                    )
                  }
                />
                <Button
                  isIconOnly
                  size="sm"
                  variant="ghost"
                  aria-label="Remove mapping"
                  onPress={() => setRows(prev => prev.filter((_, i) => i !== idx))}
                >
                  <Trash2 className="h-3.5 w-3.5 text-red-500" />
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <ModalDialog
      open={open}
      title={isZh ? `导入批次样本 · ${batchName}` : `Import Batch Samples · ${batchName}`}
      subtitle={
        isZh
          ? "支持 JSONL/CSV 映射预标注（含音频/媒体上传预览校验）、直接 JSON 样本导入及 Dialogue 对话包导入。"
          : "Import via mapped JSONL/CSV (with media upload & validation preview), direct JSON samples, or Dialogue packages."
      }
      maxWidthClass="max-w-3xl"
      onClose={onClose}
      footer={
        <>
          <Button size="sm" variant="ghost" onPress={onClose} isDisabled={busy}>
            {isZh ? "取消" : "Cancel"}
          </Button>
          {tab === "mapped" && (
            <>
              <Button
                size="sm"
                variant="secondary"
                isDisabled={busy || uploadingMedia}
                onPress={() => void handleMappedImport(true)}
              >
                <Eye className="h-3.5 w-3.5" />
                {isZh ? "预览校验" : "Preview & Validate"}
              </Button>
              <Button
                size="sm"
                variant="primary"
                isDisabled={busy || uploadingMedia}
                onPress={() => void handleMappedImport(false)}
              >
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                {isZh ? "确认写入批次" : "Confirm Import"}
              </Button>
            </>
          )}
          {tab === "json" && (
            <Button
              size="sm"
              variant="primary"
              isDisabled={busy}
              onPress={() => void handleDirectJsonImport()}
            >
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              {isZh ? "导入 JSON 样本" : "Import JSON Samples"}
            </Button>
          )}
          {tab === "dialogue" && (
            <Button
              size="sm"
              variant="primary"
              isDisabled={busy}
              onPress={() => void handleDialogueImport()}
            >
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              {isZh ? "导入对话包" : "Import Dialogue Package"}
            </Button>
          )}
        </>
      }
    >
      {/* Mode Selector */}
      <div className="flex flex-wrap gap-1.5 rounded-xl border border-cedar-border bg-cedar-bg p-1">
        {(
          [
            ["mapped", isZh ? "JSONL / CSV 映射导入" : "JSONL / CSV Mapped", <FileSpreadsheet className="h-3.5 w-3.5" />],
            ["json", isZh ? "直接 JSON 样本" : "Direct JSON Samples", <FileJson className="h-3.5 w-3.5" />],
            ["dialogue", isZh ? "Dialogue 对话包" : "Dialogue Package", <GitBranch className="h-3.5 w-3.5" />],
          ] as [ImportTab, string, React.ReactNode][]
        ).map(([key, label, icon]) => (
          <button
            key={key}
            type="button"
            onClick={() => {
              setTab(key);
              resetFeedback();
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              tab === key
                ? "bg-cedar-primary text-white shadow-xs"
                : "text-cedar-muted hover:bg-cedar-surface hover:text-cedar-ink"
            }`}
          >
            {icon}
            <span>{label}</span>
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 break-words">
          {error}
        </div>
      )}

      {/* TAB 1: MAPPED JSONL / CSV + PRE-ANNOTATIONS + MEDIA UPLOAD */}
      {tab === "mapped" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">
                {isZh ? "文件格式" : "File Format"}
              </label>
              <CedarSelect
                size="sm"
                className="w-full"
                value={fileFormat}
                onChange={v => {
                  setFileFormat(v as "jsonl" | "csv");
                  setPreviewItems(null);
                }}
                options={[
                  { value: "jsonl", label: "JSONL" },
                  { value: "csv", label: "CSV" },
                ]}
              />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <label className="text-xs font-semibold text-cedar-muted">
                {isZh ? "样本唯一键字段 (sample_key_field)" : "Sample Key Field"}
              </label>
              <Input
                value={sampleKeyField}
                onChange={e => setSampleKeyField(e.target.value)}
                placeholder="sample_key"
                className="w-full"
              />
            </div>
          </div>

          {/* Media Upload Strip */}
          <div className="rounded-xl border border-cedar-separator bg-cedar-bg p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-semibold text-cedar-ink">
                  {isZh ? "媒体附件上传（可选，自动绑定为 media_assets）" : "Media Assets Upload (optional)"}
                </div>
                <div className="text-[11px] text-cedar-muted">
                  {isZh
                    ? "上传 .wav / .mp3 / 图片后，在映射中选择「绑定单媒体」或「拆分多音频」即可按文件名关联。"
                    : "Upload .wav/.mp3/image files to bind them by filename using Bind Media or Split Media."}
                </div>
              </div>
              <div>
                <input
                  ref={mediaFileInputRef}
                  type="file"
                  multiple
                  accept="audio/*,image/*,.wav,.mp3,.flac,.ogg,.m4a"
                  className="hidden"
                  onChange={e => {
                    void handleUploadMediaFiles(e.target.files);
                    e.target.value = "";
                  }}
                />
                <Button
                  size="sm"
                  variant="secondary"
                  isDisabled={uploadingMedia}
                  onPress={() => mediaFileInputRef.current?.click()}
                >
                  {uploadingMedia ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Upload className="h-3.5 w-3.5" />
                  )}
                  {isZh ? "上传音频 / 媒体" : "Upload Media"}
                </Button>
              </div>
            </div>
            {Object.keys(mediaAssets).length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.values(mediaAssets).map(asset => (
                  <Chip key={asset.filename} size="sm" variant="soft" color="accent">
                    {asset.filename} ({Math.max(1, Math.round(asset.size / 1024))} KB)
                    <button
                      type="button"
                      className="ml-1.5 text-cedar-muted hover:text-red-500"
                      onClick={() =>
                        setMediaAssets(prev => {
                          const next = { ...prev };
                          delete next[asset.filename];
                          return next;
                        })
                      }
                    >
                      ×
                    </button>
                  </Chip>
                ))}
              </div>
            )}
          </div>

          {/* Metadata Content */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-cedar-muted">
                {isZh ? "JSONL / CSV 样本数据内容" : "JSONL / CSV Content"}
              </label>
              <div>
                <input
                  ref={metaFileInputRef}
                  type="file"
                  accept=".jsonl,.csv,.txt"
                  className="hidden"
                  onChange={e => {
                    const f = e.target.files?.[0];
                    if (f) {
                      if (f.name.toLowerCase().endsWith(".csv")) setFileFormat("csv");
                      else if (f.name.toLowerCase().endsWith(".jsonl")) setFileFormat("jsonl");
                      readTextFile(f, txt => {
                        setMappedContent(txt);
                        setPreviewItems(null);
                      });
                    }
                    e.target.value = "";
                  }}
                />
                <Button size="sm" variant="ghost" onPress={() => metaFileInputRef.current?.click()}>
                  <Upload className="h-3.5 w-3.5" />
                  {isZh ? "从文件读取" : "Load File"}
                </Button>
              </div>
            </div>
            <TextArea
              rows={5}
              value={mappedContent}
              onChange={e => {
                setMappedContent(e.target.value);
                setPreviewItems(null);
              }}
              placeholder={
                fileFormat === "csv"
                  ? "sample_key,prompt,audio_file,transcript\nsample-001,Transcribe audio,clip1.wav,Hello world"
                  : '{"sample_key":"sample-001","prompt":"Transcribe audio","transcript":"Hello world"}'
              }
              className="w-full font-mono text-xs"
            />
          </div>

          {renderMappingEditor(
            isZh ? "输入字段映射 (input_mapping)" : "Input Field Mapping (input_mapping)",
            inputRows,
            setInputRows,
          )}
          {renderMappingEditor(
            isZh ? "预标注字段映射 (annotation_mapping，可选)" : "Pre-Annotation Mapping (annotation_mapping, optional)",
            annRows,
            setAnnRows,
          )}

          {previewItems && (
            <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" />
                {isZh
                  ? `预览校验通过：共 ${previewItems.length} 条样本（展示前 ${Math.min(5, previewItems.length)} 条）`
                  : `Validation passed: ${previewItems.length} sample(s) ready (showing first ${Math.min(5, previewItems.length)})`}
              </div>
              <div className="space-y-2 max-h-60 overflow-y-auto">
                {previewItems.slice(0, 5).map(item => (
                  <div
                    key={item.stable_sample_key}
                    className="rounded-lg border border-emerald-200 bg-white p-3 space-y-1.5 text-xs"
                  >
                    <div className="font-mono font-bold text-cedar-ink">{item.stable_sample_key}</div>
                    <StructuredFields data={item.input_payload} />
                    {item.annotation_payload && (
                      <div className="border-t border-cedar-separator pt-1.5">
                        <span className="text-[11px] font-semibold text-cedar-primary">
                          {isZh ? "预标注：" : "Pre-annotation:"}
                        </span>
                        <StructuredFields data={item.annotation_payload} />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: DIRECT JSON SAMPLES */}
      {tab === "json" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="text-xs font-semibold text-cedar-muted">
              {isZh
                ? "样本数组 JSON（包含 stable_sample_key 与 input_payload）"
                : "Samples JSON Array (stable_sample_key + input_payload)"}
            </label>
            <div className="flex items-center gap-1.5">
              <Button
                size="sm"
                variant="ghost"
                onPress={() =>
                  setDirectJson(
                    JSON.stringify(
                      [
                        {
                          stable_sample_key: "sample-001",
                          input_payload: { prompt: "Please review this utterance." },
                          priority: 0,
                        },
                      ],
                      null,
                      2,
                    ),
                  )
                }
              >
                {isZh ? "填入示例" : "Fill Example"}
              </Button>
              <input
                ref={jsonFileInputRef}
                type="file"
                accept=".json"
                className="hidden"
                onChange={e => {
                  const f = e.target.files?.[0];
                  if (f) readTextFile(f, setDirectJson);
                  e.target.value = "";
                }}
              />
              <Button size="sm" variant="secondary" onPress={() => jsonFileInputRef.current?.click()}>
                <Upload className="h-3.5 w-3.5" />
                {isZh ? "读取 .json" : "Load .json"}
              </Button>
            </div>
          </div>
          <TextArea
            rows={10}
            value={directJson}
            onChange={e => setDirectJson(e.target.value)}
            placeholder='[{"stable_sample_key":"sample-001","input_payload":{"text":"Hello"}}]'
            className="w-full font-mono text-xs"
          />
        </div>
      )}

      {/* TAB 3: DIALOGUE PACKAGE */}
      {tab === "dialogue" && (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-cedar-muted">
                {isZh ? "对话包格式 (mode)" : "Package Mode"}
              </label>
              <CedarSelect
                size="sm"
                className="w-full"
                value={dialogueMode}
                onChange={v => setDialogueMode(v as "full_package" | "openai_jsonl")}
                options={[
                  { value: "full_package", label: "CEDAR Full Package (JSON)" },
                  { value: "openai_jsonl", label: "OpenAI Messages JSONL" },
                ]}
              />
            </div>
            <div className="flex items-end justify-end">
              <input
                ref={dialogueFileInputRef}
                type="file"
                accept=".json,.jsonl"
                className="hidden"
                onChange={e => {
                  const f = e.target.files?.[0];
                  if (f) readTextFile(f, setDialogueContent);
                  e.target.value = "";
                }}
              />
              <Button size="sm" variant="secondary" onPress={() => dialogueFileInputRef.current?.click()}>
                <Upload className="h-3.5 w-3.5" />
                {isZh ? "读取对话包文件" : "Load Package File"}
              </Button>
            </div>
          </div>
          <TextArea
            rows={10}
            value={dialogueContent}
            onChange={e => setDialogueContent(e.target.value)}
            placeholder={
              dialogueMode === "openai_jsonl"
                ? '{"sample_key":"dlg-001","messages":[{"role":"user","content":"Hi"},{"role":"assistant","content":"Hello!"}]}'
                : '{"samples":[{"sample_key":"dlg-001","graph":{"schema_version":1,"nodes":[],"edges":[]}}]}'
            }
            className="w-full font-mono text-xs"
          />
        </div>
      )}
    </ModalDialog>
  );
}
