import { Chip } from "@heroui/react";
import { AudioLines, GitBranch } from "lucide-react";

const AUDIO_EXT_RE = /\.(wav|mp3|flac|ogg|m4a|aac|webm)$/i;

function isAudioMediaObject(obj: Record<string, unknown>): boolean {
  const filename = String(obj.filename ?? obj.storage_key ?? "");
  const contentType = String(obj.content_type ?? "");
  return AUDIO_EXT_RE.test(filename) || contentType.startsWith("audio/");
}

function renderMediaObject(obj: Record<string, unknown>, key?: number | string) {
  const label = String(obj.filename ?? obj.storage_key ?? "media");
  const downloadUrl = typeof obj.download_url === "string" ? obj.download_url : null;
  if (downloadUrl && isAudioMediaObject(obj)) {
    return (
      <div
        key={key}
        className="flex flex-col gap-1.5 rounded-xl border border-[#e7e4f3] bg-cedar-bg px-3 py-2 w-full max-w-md"
      >
        <div className="flex items-center gap-1.5 text-xs font-medium text-cedar-primary-hover">
          <AudioLines className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">{label}</span>
        </div>
        <audio controls preload="none" src={downloadUrl} className="h-8 w-full" />
      </div>
    );
  }
  return (
    <Chip key={key} size="sm" variant="soft" color="accent">
      <AudioLines className="mr-1 inline h-3 w-3" />
      {label}
    </Chip>
  );
}

/** Renders structured domain payloads cleanly for humans — ZERO raw JSON strings ever shown in UI. */
export function StructuredFields({
  data,
  emptyLabel = "—",
}: {
  data: Record<string, unknown> | null | undefined;
  emptyLabel?: string;
}) {
  if (!data || Object.keys(data).length === 0) {
    return <span className="text-xs text-cedar-subtle">{emptyLabel}</span>;
  }

  return (
    <div className="flex flex-col gap-1.5">
      {Object.entries(data).map(([key, value]) => (
        <div key={key} className="flex flex-wrap items-start gap-2 text-xs">
          <span className="font-medium text-cedar-muted min-w-[72px] shrink-0">{key}:</span>
          <div className="flex-1 text-cedar-ink break-words">{renderValue(value)}</div>
        </div>
      ))}
    </div>
  );
}

function renderValue(value: unknown) {
  if (value === null || value === undefined || value === "") {
    return <span className="text-cedar-subtle">—</span>;
  }
  if (typeof value === "boolean") {
    return (
      <Chip size="sm" variant="soft" color={value ? "success" : "default"}>
        {value ? "Yes" : "No"}
      </Chip>
    );
  }
  if (typeof value === "number") {
    return <span className="font-medium tabular-nums">{value}</span>;
  }
  if (typeof value === "string") {
    return <span>{value}</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-cedar-subtle">—</span>;
    return (
      <div className="flex flex-wrap gap-1.5">
        {value.map((item, idx) => {
          if (item && typeof item === "object") {
            const obj = item as Record<string, unknown>;
            if (obj.filename || obj.storage_key) {
              return renderMediaObject(obj, idx);
            }
            return (
              <span key={idx} className="rounded-lg bg-cedar-surface-muted px-2 py-0.5 text-xs">
                {Object.entries(obj)
                  .map(([k, v]) => `${k}: ${String(v)}`)
                  .join(" · ")}
              </span>
            );
          }
          return (
            <Chip key={idx} size="sm" variant="soft">
              {String(item)}
            </Chip>
          );
        })}
      </div>
    );
  }
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    if (obj.filename || obj.storage_key) {
      return renderMediaObject(obj);
    }
    // Dialogue graph summary
    if (Array.isArray(obj.nodes) && Array.isArray(obj.edges)) {
      return (
        <Chip size="sm" variant="soft" color="accent">
          <GitBranch className="mr-1 inline h-3 w-3" />
          Dialogue Graph ({obj.nodes.length} nodes · {obj.edges.length} edges)
        </Chip>
      );
    }
    if (obj.graph && typeof obj.graph === "object") {
      return renderValue(obj.graph);
    }
    return (
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(obj).map(([k, v]) => (
          <Chip key={k} size="sm" variant="soft">
            {k}: {typeof v === "object" ? "…" : String(v)}
          </Chip>
        ))}
      </div>
    );
  }
  return <span>{String(value)}</span>;
}
