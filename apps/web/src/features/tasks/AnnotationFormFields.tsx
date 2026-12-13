import { Chip, Input, Switch, TextArea } from "@heroui/react";
import { ACTIVITY_SIGNAL_TYPES, type ActivitySignalType, type Locale } from "../../core/enums";

export interface SchemaPropertyDef {
  type?: string;
  enum?: string[];
  items?: { type?: string; enum?: string[] };
  minimum?: number;
  maximum?: number;
  title?: string;
  description?: string;
  component?: string;
  options?: string[];
}

export interface UiSchemaItem {
  key?: string;
  component?: string;
  field?: string;
  label?: string;
  placeholder?: string;
  options?: string[];
}

interface AnnotationFormFieldsProps {
  annotationSchema: Record<string, unknown>;
  uiItems?: UiSchemaItem[];
  values: Record<string, unknown>;
  rawJsonTexts: Record<string, string>;
  jsonErrors: Record<string, string>;
  readOnly: boolean;
  locale: Locale;
  onValueChange: (key: string, value: unknown, signal: ActivitySignalType) => void;
  onJsonTextChange: (key: string, text: string, parsed: unknown | undefined, error: string | null) => void;
}

export function resolveAnnotationControlKind(
  key: string,
  def: SchemaPropertyDef,
  uiItem?: UiSchemaItem,
): "boolean" | "multi_choice" | "select" | "slider" | "number" | "json_editor" | "asr" | "text" | "transcript" {
  const comp = uiItem?.component ?? def.component;
  if (comp === "boolean" || def.type === "boolean") return "boolean";
  if (comp === "multi_choice") return "multi_choice";
  if (comp === "asr_annotation" || comp === "asr") return "asr";
  if (comp === "json_editor") return "json_editor";
  if (comp === "slider") return "slider";
  if (comp === "select" || comp === "choice") return "select";
  if (comp === "number") return "number";
  if (comp === "text") return "text";
  if (comp === "transcript") return "transcript";

  if (def.type === "array") {
    const itemEnum = def.items?.enum ?? def.enum ?? uiItem?.options;
    if (Array.isArray(itemEnum) && itemEnum.length > 0) return "multi_choice";
    if (/segment|asr|utterance/i.test(key)) return "asr";
    return "json_editor";
  }
  if (def.type === "object") return "json_editor";
  if (Array.isArray(def.enum) && def.enum.length > 0) return "select";
  if (def.type === "number" || def.type === "integer") {
    if (typeof def.minimum === "number" && typeof def.maximum === "number") return "slider";
    if (/mos|rating|slider/i.test(key)) return "slider";
    return "number";
  }
  return "transcript";
}

export function serializeAnnotationPayload(
  annotationSchema: Record<string, unknown>,
  values: Record<string, unknown>,
  rawJsonTexts: Record<string, string>,
  uiItems?: UiSchemaItem[],
): { payload: Record<string, unknown>; errors: Record<string, string> } {
  const props = (annotationSchema?.properties ?? {}) as Record<string, SchemaPropertyDef>;
  const uiMap = new Map<string, UiSchemaItem>();
  for (const item of uiItems ?? []) {
    if (item.field?.startsWith("annotation.")) {
      uiMap.set(item.field.slice("annotation.".length), item);
    }
  }

  const allKeys = Array.from(new Set([...Object.keys(props), ...Object.keys(values)]));
  const payload: Record<string, unknown> = {};
  const errors: Record<string, string> = {};

  for (const key of allKeys) {
    const def = props[key] ?? {};
    const kind = resolveAnnotationControlKind(key, def, uiMap.get(key));
    const current = values[key];

    if (kind === "boolean") {
      payload[key] = Boolean(current);
      continue;
    }

    if (kind === "multi_choice") {
      payload[key] = Array.isArray(current) ? current.map(String) : [];
      continue;
    }

    if (kind === "number" || kind === "slider") {
      if (current === "" || current === null || current === undefined) {
        payload[key] = null;
      } else {
        const num = Number(current);
        payload[key] = Number.isFinite(num) ? (def.type === "integer" ? Math.round(num) : num) : null;
      }
      continue;
    }

    if (kind === "json_editor" || kind === "asr") {
      const raw = rawJsonTexts[key];
      if (raw !== undefined) {
        const trimmed = raw.trim();
        if (!trimmed) {
          payload[key] = def.type === "array" ? [] : def.type === "object" ? {} : "";
        } else if (kind === "asr" && def.type === "string") {
          payload[key] = trimmed;
        } else {
          try {
            payload[key] = JSON.parse(trimmed);
          } catch {
            if (kind === "asr" && !trimmed.startsWith("[") && !trimmed.startsWith("{")) {
              payload[key] = trimmed;
            } else {
              errors[key] = "Invalid JSON syntax";
            }
          }
        }
      } else if (current !== undefined) {
        payload[key] = current;
      }
      continue;
    }

    payload[key] = current === null || current === undefined ? "" : String(current);
  }

  return { payload, errors };
}

export function AnnotationFormFields({
  annotationSchema,
  uiItems,
  values,
  rawJsonTexts,
  jsonErrors,
  readOnly,
  locale,
  onValueChange,
  onJsonTextChange,
}: AnnotationFormFieldsProps) {
  const isZh = locale === "zh-CN";
  const schemaProps = (annotationSchema?.properties ?? {}) as Record<string, SchemaPropertyDef>;
  const requiredSet = new Set(
    Array.isArray(annotationSchema?.required)
      ? annotationSchema.required.filter((k): k is string => typeof k === "string")
      : [],
  );

  const uiMap = new Map<string, UiSchemaItem>();
  for (const item of uiItems ?? []) {
    if (item.field?.startsWith("annotation.")) {
      uiMap.set(item.field.slice("annotation.".length), item);
    }
  }

  const entries: Array<[string, SchemaPropertyDef]> =
    Object.keys(schemaProps).length > 0
      ? Object.entries(schemaProps)
      : Object.keys(values).map(k => [k, { type: typeof values[k] === "boolean" ? "boolean" : "string" }]);

  return (
    <div className="space-y-4">
      {entries.map(([key, def]) => {
        const uiItem = uiMap.get(key);
        const kind = resolveAnnotationControlKind(key, def, uiItem);
        const label = uiItem?.label ?? def.title ?? key;
        const isRequired = requiredSet.has(key);
        const options = uiItem?.options ?? def.enum ?? def.items?.enum ?? [];
        const val = values[key];

        return (
          <div key={key} className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-cedar-ink">
                {label}
                {isRequired && <span className="ml-1 text-red-500">*</span>}
              </label>
              <span className="font-mono text-[10px] text-cedar-subtle">{kind}</span>
            </div>

            {kind === "boolean" && (
              <div className="flex items-center justify-between rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2.5">
                <span className="text-xs text-cedar-muted">
                  {Boolean(val) ? (isZh ? "是 (True)" : "Yes (True)") : isZh ? "否 (False)" : "No (False)"}
                </span>
                <Switch
                  size="sm"
                  isDisabled={readOnly}
                  isSelected={Boolean(val)}
                  onChange={checked => onValueChange(key, checked, ACTIVITY_SIGNAL_TYPES.LABEL_SELECT)}
                >
                  <Switch.Control>
                    <Switch.Thumb />
                  </Switch.Control>
                </Switch>
              </div>
            )}

            {kind === "multi_choice" && (
              <div className="flex flex-wrap gap-2 rounded-xl border border-cedar-separator bg-cedar-bg p-3">
                {options.length === 0 ? (
                  <span className="text-xs text-cedar-subtle">
                    {isZh ? "未配置可选项" : "No options defined"}
                  </span>
                ) : (
                  options.map(opt => {
                    const selectedList = Array.isArray(val) ? val.map(String) : [];
                    const checked = selectedList.includes(opt);
                    return (
                      <label
                        key={opt}
                        className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                          checked
                            ? "border-cedar-primary bg-cedar-primary-soft text-cedar-primary-hover"
                            : "border-cedar-border bg-white text-cedar-ink hover:bg-cedar-surface-muted"
                        } ${readOnly ? "opacity-60 cursor-not-allowed" : ""}`}
                      >
                        <input
                          type="checkbox"
                          disabled={readOnly}
                          checked={checked}
                          onChange={() => {
                            const next = checked
                              ? selectedList.filter(item => item !== opt)
                              : [...selectedList, opt];
                            onValueChange(key, next, ACTIVITY_SIGNAL_TYPES.LABEL_SELECT);
                          }}
                          className="accent-indigo-600"
                        />
                        <span>{opt}</span>
                      </label>
                    );
                  })
                )}
              </div>
            )}

            {kind === "select" && (
              <select
                className="cedar-select w-full"
                disabled={readOnly}
                value={typeof val === "string" || typeof val === "number" ? String(val) : ""}
                onChange={e => onValueChange(key, e.target.value, ACTIVITY_SIGNAL_TYPES.LABEL_SELECT)}
              >
                <option value="">{isZh ? "请选择..." : "Select..."}</option>
                {options.map(opt => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            )}

            {kind === "slider" && (
              <div className="flex items-center gap-3 rounded-xl border border-cedar-separator bg-cedar-bg px-3.5 py-2.5">
                <input
                  type="range"
                  disabled={readOnly}
                  min={def.minimum ?? 1}
                  max={def.maximum ?? 5}
                  step={def.type === "integer" ? 1 : 0.5}
                  value={val === null || val === undefined || val === "" ? (def.minimum ?? 1) : Number(val)}
                  onChange={e =>
                    onValueChange(key, Number(e.target.value), ACTIVITY_SIGNAL_TYPES.LABEL_SELECT)
                  }
                  className="flex-1 accent-indigo-600"
                />
                <Input
                  type="number"
                  disabled={readOnly}
                  min={def.minimum}
                  max={def.maximum}
                  step={def.type === "integer" ? 1 : 0.5}
                  value={val === null || val === undefined ? "" : String(val)}
                  onChange={e =>
                    onValueChange(
                      key,
                      e.target.value === "" ? "" : Number(e.target.value),
                      ACTIVITY_SIGNAL_TYPES.EDIT,
                    )
                  }
                  className="w-24 text-center font-mono"
                />
              </div>
            )}

            {kind === "number" && (
              <Input
                type="number"
                disabled={readOnly}
                placeholder={uiItem?.placeholder ?? "0"}
                value={val === null || val === undefined ? "" : String(val)}
                onChange={e =>
                  onValueChange(
                    key,
                    e.target.value === "" ? "" : Number(e.target.value),
                    ACTIVITY_SIGNAL_TYPES.EDIT,
                  )
                }
                className="w-full"
              />
            )}

            {(kind === "json_editor" || kind === "asr") && (
              <div className="space-y-1">
                <TextArea
                  rows={kind === "asr" ? 4 : 5}
                  disabled={readOnly}
                  placeholder={
                    kind === "asr"
                      ? isZh
                        ? '输入转写文本或 JSON 分段数组（如 [{"start":0,"end":2.5,"text":"你好"}]）'
                        : 'Enter transcript or JSON segments (e.g. [{"start":0,"end":2.5,"text":"Hello"}])'
                      : '{"key": "value"}'
                  }
                  value={
                    rawJsonTexts[key] ??
                    (typeof val === "string"
                      ? val
                      : val !== undefined && val !== null
                        ? JSON.stringify(val, null, 2)
                        : "")
                  }
                  onChange={e => {
                    const nextText = e.target.value;
                    const trimmed = nextText.trim();
                    if (!trimmed) {
                      onJsonTextChange(key, nextText, def.type === "array" ? [] : {}, null);
                      return;
                    }
                    if (kind === "asr" && !trimmed.startsWith("[") && !trimmed.startsWith("{")) {
                      onJsonTextChange(key, nextText, nextText, null);
                      return;
                    }
                    try {
                      const parsed = JSON.parse(trimmed) as unknown;
                      onJsonTextChange(key, nextText, parsed, null);
                    } catch {
                      onJsonTextChange(
                        key,
                        nextText,
                        undefined,
                        isZh ? "JSON 语法错误，请检查括号与引号。" : "Invalid JSON syntax.",
                      );
                    }
                  }}
                  className="w-full font-mono text-xs"
                />
                {jsonErrors[key] && (
                  <Chip size="sm" variant="soft" color="danger">
                    {jsonErrors[key]}
                  </Chip>
                )}
              </div>
            )}

            {kind === "text" && (
              <Input
                disabled={readOnly}
                placeholder={uiItem?.placeholder ?? (isZh ? "请输入..." : "Enter value...")}
                value={typeof val === "string" ? val : val === null || val === undefined ? "" : String(val)}
                onChange={e => onValueChange(key, e.target.value, ACTIVITY_SIGNAL_TYPES.EDIT)}
                className="w-full"
              />
            )}

            {kind === "transcript" && (
              <TextArea
                rows={3}
                disabled={readOnly}
                placeholder={uiItem?.placeholder ?? (isZh ? "请输入标注内容..." : "Enter annotation...")}
                value={typeof val === "string" ? val : val === null || val === undefined ? "" : String(val)}
                onChange={e => onValueChange(key, e.target.value, ACTIVITY_SIGNAL_TYPES.EDIT)}
                className="w-full"
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
