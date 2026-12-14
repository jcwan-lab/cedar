import { useMemo, useState } from "react";
import { Button, Input, TextArea } from "@heroui/react";
import { Code2, ListTree, Plus, Trash2 } from "lucide-react";
import { CedarSelect } from "../../components/CedarSelect";
import type { Locale } from "../../core/enums";

type FieldValueType = "string" | "number" | "boolean" | "json";

interface StructuredRow {
  key: string;
  type: FieldValueType;
  value: unknown;
}

function detectType(val: unknown): FieldValueType {
  if (typeof val === "number") return "number";
  if (typeof val === "boolean") return "boolean";
  if (typeof val === "string") return "string";
  return "json";
}

function parseJsonObject(raw: string): Record<string, unknown> | null {
  const trimmed = raw.trim();
  if (!trimmed) return {};
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
    return null;
  } catch {
    return null;
  }
}

interface StructuredJsonFieldsEditorProps {
  /** Serialized JSON string (or empty string) stored on the node/tool_call. */
  value: string;
  onChange: (nextJson: string) => void;
  locale: Locale;
  readOnly?: boolean;
  label?: string;
  emptyHint?: string;
  compact?: boolean;
}

/**
 * Encapsulates a JSON object string into a human-friendly Key-Value form UI
 * (string / number / boolean / nested JSON) so annotators never hand-edit raw JSON.
 * Falls back gracefully to plain text when the value is not a JSON object, and offers
 * an optional Raw JSON toggle for engineers.
 */
export function StructuredJsonFieldsEditor({
  value,
  onChange,
  locale,
  readOnly = false,
  label,
  emptyHint,
  compact = false,
}: StructuredJsonFieldsEditorProps) {
  const isZh = locale === "zh-CN";
  const parsedObj = useMemo(() => parseJsonObject(value), [value]);
  const [rawMode, setRawMode] = useState(false);
  const [newKey, setNewKey] = useState("");
  const [newType, setNewType] = useState<FieldValueType>("string");

  const rows = useMemo<StructuredRow[]>(() => {
    if (!parsedObj) return [];
    return Object.entries(parsedObj).map(([key, val]) => ({
      key,
      type: detectType(val),
      value: val,
    }));
  }, [parsedObj]);

  function commitObject(nextObj: Record<string, unknown>) {
    onChange(JSON.stringify(nextObj));
  }

  function handleUpdateValue(key: string, nextVal: unknown) {
    if (!parsedObj || readOnly) return;
    commitObject({ ...parsedObj, [key]: nextVal });
  }

  function handleRenameKey(oldKey: string, nextKey: string) {
    if (!parsedObj || readOnly) return;
    const trimmed = nextKey.trim();
    if (!trimmed || trimmed === oldKey || trimmed in parsedObj) return;
    const nextObj: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(parsedObj)) {
      nextObj[k === oldKey ? trimmed : k] = v;
    }
    commitObject(nextObj);
  }

  function handleChangeType(key: string, nextType: FieldValueType) {
    if (!parsedObj || readOnly) return;
    const cur = parsedObj[key];
    let converted: unknown = "";
    if (nextType === "number") {
      const n = Number(cur);
      converted = Number.isFinite(n) ? n : 0;
    } else if (nextType === "boolean") {
      converted = Boolean(cur);
    } else if (nextType === "json") {
      converted = typeof cur === "object" && cur !== null ? cur : {};
    } else {
      converted = cur === null || cur === undefined ? "" : String(cur);
    }
    commitObject({ ...parsedObj, [key]: converted });
  }

  function handleRemoveField(key: string) {
    if (!parsedObj || readOnly) return;
    const nextObj = { ...parsedObj };
    delete nextObj[key];
    commitObject(nextObj);
  }

  function handleAddField() {
    if (!parsedObj || readOnly) return;
    const trimmed = newKey.trim();
    if (!trimmed || trimmed in parsedObj) return;
    const defaultVal =
      newType === "number" ? 0 : newType === "boolean" ? false : newType === "json" ? {} : "";
    commitObject({ ...parsedObj, [trimmed]: defaultVal });
    setNewKey("");
  }

  const showRaw = rawMode || parsedObj === null;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        {label ? (
          <span className="text-[11px] font-semibold text-cedar-muted">{label}</span>
        ) : (
          <span />
        )}
        {parsedObj !== null && (
          <button
            type="button"
            onClick={() => setRawMode(v => !v)}
            className="inline-flex items-center gap-1 rounded-md border border-cedar-separator bg-cedar-surface-subtle px-2 py-0.5 text-[10px] font-medium text-cedar-muted hover:border-cedar-primary hover:text-cedar-primary transition-colors"
            title={isZh ? "切换结构化表单 / 原始 JSON" : "Toggle Form / Raw JSON"}
          >
            {showRaw ? (
              <>
                <ListTree className="h-3 w-3" />
                {isZh ? "表单视图" : "Form"}
              </>
            ) : (
              <>
                <Code2 className="h-3 w-3" />
                JSON
              </>
            )}
          </button>
        )}
      </div>

      {showRaw ? (
        <div className="space-y-1">
          <TextArea
            rows={compact ? 3 : 5}
            readOnly={readOnly}
            value={value}
            onChange={e => {
              if (!readOnly) onChange(e.target.value);
            }}
            className="w-full font-mono text-xs"
            placeholder={isZh ? "输入 JSON 或文本..." : "Enter JSON or text..."}
          />
          {parsedObj === null && value.trim().length > 0 && (
            <div className="text-[10px] text-amber-700">
              {isZh
                ? "当前内容不是标准 JSON 对象，已自动切为文本模式。"
                : "Content is not a JSON object; showing plain text editor."}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2 rounded-xl border border-cedar-separator bg-cedar-bg/70 p-2.5">
          {rows.length === 0 ? (
            <div className="py-1.5 text-center text-[11px] text-cedar-subtle">
              {emptyHint ?? (isZh ? "暂无字段，可在下方添加" : "No fields yet")}
            </div>
          ) : (
            <div className="space-y-2">
              {rows.map(row => (
                <div
                  key={row.key}
                  className="rounded-lg border border-cedar-separator bg-white p-2 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-1.5">
                    {readOnly ? (
                      <span className="font-mono text-[11px] font-semibold text-cedar-ink truncate">
                        {row.key}
                      </span>
                    ) : (
                      <input
                        type="text"
                        defaultValue={row.key}
                        onBlur={e => handleRenameKey(row.key, e.target.value)}
                        className="min-w-0 flex-1 rounded border border-transparent bg-transparent px-1 py-0.5 font-mono text-[11px] font-semibold text-cedar-ink hover:border-cedar-border focus:border-cedar-primary focus:bg-cedar-bg focus:outline-none"
                        aria-label="Field name"
                      />
                    )}
                    <div className="flex items-center gap-1 shrink-0">
                      {!readOnly && (
                        <select
                          value={row.type}
                          onChange={e => handleChangeType(row.key, e.target.value as FieldValueType)}
                          className="rounded border border-cedar-separator bg-cedar-surface-subtle px-1.5 py-0.5 text-[10px] text-cedar-muted focus:border-cedar-primary focus:outline-none"
                          aria-label="Field type"
                        >
                          <option value="string">{isZh ? "文本" : "Text"}</option>
                          <option value="number">{isZh ? "数值" : "Number"}</option>
                          <option value="boolean">{isZh ? "布尔" : "Bool"}</option>
                          <option value="json">JSON</option>
                        </select>
                      )}
                      {!readOnly && (
                        <button
                          type="button"
                          onClick={() => handleRemoveField(row.key)}
                          className="rounded p-0.5 text-cedar-subtle hover:bg-red-50 hover:text-red-500 transition-colors"
                          title={isZh ? "删除字段" : "Remove field"}
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                  </div>

                  {row.type === "boolean" ? (
                    <label className="flex items-center gap-2 text-xs text-cedar-ink cursor-pointer">
                      <input
                        type="checkbox"
                        disabled={readOnly}
                        checked={Boolean(row.value)}
                        onChange={e => handleUpdateValue(row.key, e.target.checked)}
                        className="h-3.5 w-3.5 accent-indigo-600 rounded"
                      />
                      <span>{row.value ? "true" : "false"}</span>
                    </label>
                  ) : row.type === "number" ? (
                    <Input
                      type="number"
                      step="any"
                      readOnly={readOnly}
                      value={String(row.value ?? "")}
                      onChange={e => {
                        if (readOnly) return;
                        const num = Number(e.target.value);
                        handleUpdateValue(row.key, Number.isFinite(num) ? num : 0);
                      }}
                      className="w-full text-xs"
                    />
                  ) : row.type === "json" ? (
                    <Input
                      readOnly={readOnly}
                      value={JSON.stringify(row.value)}
                      onChange={e => {
                        if (readOnly) return;
                        try {
                          handleUpdateValue(row.key, JSON.parse(e.target.value));
                        } catch {
                          // Wait for valid JSON input
                        }
                      }}
                      className="w-full font-mono text-xs"
                    />
                  ) : (
                    <Input
                      readOnly={readOnly}
                      value={String(row.value ?? "")}
                      onChange={e => {
                        if (!readOnly) handleUpdateValue(row.key, e.target.value);
                      }}
                      className="w-full text-xs"
                    />
                  )}
                </div>
              ))}
            </div>
          )}

          {!readOnly && (
            <div className="flex items-center gap-1.5 pt-1 border-t border-cedar-separator/70">
              <Input
                value={newKey}
                onChange={e => setNewKey(e.target.value)}
                placeholder={isZh ? "新字段名..." : "New field..."}
                className="min-w-0 flex-1 text-xs"
              />
              <CedarSelect
                size="sm"
                className="w-20 shrink-0"
                value={newType}
                onChange={v => setNewType(v as FieldValueType)}
                options={[
                  { value: "string", label: isZh ? "文本" : "Text" },
                  { value: "number", label: isZh ? "数值" : "Num" },
                  { value: "boolean", label: isZh ? "布尔" : "Bool" },
                ]}
              />
              <Button
                isIconOnly
                size="sm"
                variant="secondary"
                isDisabled={!newKey.trim() || newKey.trim() in parsedObj}
                onPress={handleAddField}
                aria-label={isZh ? "添加字段" : "Add field"}
              >
                <Plus className="h-3.5 w-3.5" />
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
