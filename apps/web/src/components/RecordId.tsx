import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import type { Locale } from "../core/enums";

export function matchesDisplayId(id: number, query: string): boolean {
  return query === String(id) || query === "#" + id;
}

interface RecordIdProps {
  value: string;
  displayId: number;
  locale: Locale;
  label?: string;
}

export function RecordId({ value, displayId, locale, label = "ID" }: RecordIdProps) {
  const [copied, setCopied] = useState<string | null>(null);
  const number = String(displayId);
  const zh = locale === "zh-CN";
  const done = copied === value;
  const action = done ? (zh ? "已复制" : "Copied") : (zh ? "复制编号" : "Copy ID");

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(null), 1600);
    return () => window.clearTimeout(timer);
  }, [copied]);

  return (
    <button
      type="button"
      className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded px-1 py-1 font-mono text-[11px] font-normal tabular-nums text-cedar-muted hover:bg-cedar-primary-soft hover:text-cedar-primary focus-visible:outline-cedar-primary"
      title={label + " #" + number + " · " + action + " · UUID " + value}
      aria-label={action + " · " + label + " #" + number}
      onClick={async event => {
        event.stopPropagation();
        try {
          await navigator.clipboard.writeText(number);
          setCopied(value);
        } catch {
          window.prompt(zh ? "请手动复制编号" : "Copy the ID manually", number);
        }
      }}
    >
      <bdi dir="ltr">#{number}</bdi>
      {done ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3 opacity-60" />}
      <span className="sr-only" role="status">{done ? action : ""}</span>
    </button>
  );
}
