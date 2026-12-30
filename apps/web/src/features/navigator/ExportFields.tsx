export type Mapping = {
  column: string;
  source: string;
  op: "direct" | "join" | "scale" | "enum_map";
  parameter: string;
};

export function fieldMapping(rules: Mapping[]): Record<string, unknown> | null {
  const entries = new Map<string, unknown>();
  for (const rule of rules) {
    const column = rule.column.trim();
    const source = rule.source.trim();
    const param = rule.parameter.trim();
    if (!column || !source || entries.has(column)) return null;
    switch (rule.op) {
      case "direct":
        entries.set(column, source);
        break;
      case "join":
        entries.set(column, { source, op: rule.op, delimiter: rule.parameter || "|" });
        break;
      case "scale":
        if (!param || !Number.isFinite(Number(param))) return null;
        entries.set(column, { source, op: rule.op, factor: Number(param) });
        break;
      case "enum_map": {
        const values = new Map<string, string>();
        for (const pair of param.split(",")) {
          const equal = pair.indexOf("=");
          const key = pair.slice(0, equal).trim();
          if (equal < 1 || !key || values.has(key)) return null;
          values.set(key, pair.slice(equal + 1).trim());
        }
        entries.set(column, { source, op: rule.op, mapping: Object.fromEntries(values) });
        break;
      }
    }
  }
  return Object.fromEntries(entries);
}

export function ExportFields({
  zh,
  rules,
  onChange,
}: {
  zh: boolean;
  rules: Mapping[];
  onChange: (rows: Mapping[]) => void;
}) {
  function update(index: number, patch: Partial<Mapping>) {
    onChange(rules.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  }
  return (
    <details>
      <summary className="cursor-pointer">
        {zh ? "字段映射" : "Field mapping"} ({rules.length})
      </summary>
      {rules.map((rule, i) => (
        <fieldset key={i} className="my-2">
          <div className="export-pair">
            <label>
              {zh ? "输出列名" : "Column"}
              <input value={rule.column} onChange={(e) => update(i, { column: e.target.value })} />
            </label>
            <label>
              {zh ? "来源字段" : "Source"}
              <input
                value={rule.source}
                placeholder="input.audios"
                onChange={(e) => update(i, { source: e.target.value })}
              />
            </label>
          </div>
          <div className="export-pair">
            <label>
              {zh ? "操作" : "Operation"}
              <select
                value={rule.op}
                onChange={(e) => update(i, { op: e.target.value as Mapping["op"], parameter: "" })}
              >
                <option value="direct">{zh ? "直出" : "Direct"}</option>
                <option value="join">{zh ? "拼接" : "Join"}</option>
                <option value="scale">{zh ? "缩放" : "Scale"}</option>
                <option value="enum_map">{zh ? "枚举映射" : "Enum map"}</option>
              </select>
            </label>
            {rule.op !== "direct" && (
              <label>
                {zh ? "参数" : "Parameter"}
                <input
                  value={rule.parameter}
                  placeholder={rule.op === "join" ? "|" : rule.op === "scale" ? "1" : "a=1,b=2"}
                  onChange={(e) => update(i, { parameter: e.target.value })}
                />
              </label>
            )}
          </div>
          <button type="button" onClick={() => onChange(rules.filter((_, j) => i !== j))}>
            {zh ? "移除" : "Remove"}
          </button>
        </fieldset>
      ))}
      <button
        type="button"
        onClick={() => onChange([...rules, { column: "", source: "", op: "direct", parameter: "" }])}
      >
        {zh ? "添加规则" : "Add rule"}
      </button>
      {fieldMapping(rules) === null && (
        <small>
          {zh ? "请补全字段和参数，列名不能重复。" : "Complete each rule and use unique column names."}
        </small>
      )}
    </details>
  );
}
