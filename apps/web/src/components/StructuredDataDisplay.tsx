import { Chip } from "@heroui/react";
import { AudioLines, GitBranch, Image as ImageIcon } from "lucide-react";
import type { Locale } from "../core/enums";

const AUDIO_EXT_RE = /\.(wav|mp3|flac|ogg|m4a|aac|webm)(\?.*)?$/i;
const IMAGE_EXT_RE = /\.(png|jpe?g|gif|webp|bmp|svg|avif)(\?.*)?$/i;
const URL_LIKE_RE = /^(https?:\/\/|\/api\/|data:image\/)/i;

function isAudioMediaObject(obj: Record<string, unknown>): boolean {
  const filename = String(obj.filename ?? obj.storage_key ?? obj.url ?? obj.download_url ?? "");
  const contentType = String(obj.content_type ?? obj.mime_type ?? "");
  return AUDIO_EXT_RE.test(filename) || contentType.startsWith("audio/");
}

function isImageMediaObject(obj: Record<string, unknown>): boolean {
  const filename = String(obj.filename ?? obj.storage_key ?? obj.url ?? obj.download_url ?? "");
  const contentType = String(obj.content_type ?? obj.mime_type ?? "");
  return IMAGE_EXT_RE.test(filename) || contentType.startsWith("image/");
}

function isImageUrlString(value: string, fieldKey?: string): boolean {
  const trimmed = value.trim();
  if (!URL_LIKE_RE.test(trimmed)) return false;
  if (trimmed.startsWith("data:image/")) return true;
  if (IMAGE_EXT_RE.test(trimmed)) return true;
  if (fieldKey && /image|img|photo|picture|thumbnail/i.test(fieldKey)) return true;
  return false;
}

function isAudioUrlString(value: string, fieldKey?: string): boolean {
  const trimmed = value.trim();
  if (!URL_LIKE_RE.test(trimmed)) return false;
  if (AUDIO_EXT_RE.test(trimmed)) return true;
  if (fieldKey && /audio|sound|voice|track/i.test(fieldKey)) return true;
  return false;
}

function renderMediaObject(
  obj: Record<string, unknown>,
  onAudioPlay?: () => void,
  key?: number | string,
) {
  const label = String(obj.label ?? obj.filename ?? obj.storage_key ?? "media");
  const mediaUrl =
    typeof obj.download_url === "string"
      ? obj.download_url
      : typeof obj.url === "string"
        ? obj.url
        : null;

  if (mediaUrl && isImageMediaObject(obj)) {
    return (
      <div
        key={key}
        className="flex flex-col gap-1.5 rounded-xl border border-[#e7e4f3] bg-cedar-bg p-2.5 max-w-sm"
      >
        <div className="flex items-center gap-1.5 text-xs font-medium text-cedar-ink">
          <ImageIcon className="h-3.5 w-3.5 shrink-0 text-cedar-primary" />
          <span className="truncate">{label}</span>
        </div>
        <img
          src={mediaUrl}
          alt={label}
          loading="lazy"
          className="max-h-56 w-auto rounded-lg border border-cedar-separator object-contain bg-white"
        />
      </div>
    );
  }

  if (mediaUrl && isAudioMediaObject(obj)) {
    return (
      <div
        key={key}
        className="flex flex-col gap-1.5 rounded-xl border border-[#e7e4f3] bg-cedar-bg px-3 py-2 w-full max-w-md"
      >
        <div className="flex items-center gap-1.5 text-xs font-medium text-cedar-primary-hover">
          <AudioLines className="h-3.5 w-3.5 shrink-0" />
          <span className="truncate">{label}</span>
        </div>
        <audio
          controls
          preload="none"
          src={mediaUrl}
          onPlay={onAudioPlay}
          onSeeked={onAudioPlay}
          className="h-8 w-full"
        />
      </div>
    );
  }

  return (
    <Chip key={key} size="sm" variant="soft" color="accent">
      {isImageMediaObject(obj) ? (
        <ImageIcon className="mr-1 inline h-3 w-3" />
      ) : (
        <AudioLines className="mr-1 inline h-3 w-3" />
      )}
      {label}
    </Chip>
  );
}

/** Renders structured domain payloads cleanly for humans — supports audio, multi-audio lists, images, and graphs. */
export function StructuredFields({
  data,
  emptyLabel = "—",
  locale = "en",
  onAudioPlay,
}: {
  data: Record<string, unknown> | null | undefined;
  emptyLabel?: string;
  locale?: Locale;
  onAudioPlay?: () => void;
}) {
  if (!data || Object.keys(data).length === 0) {
    return <span className="text-xs text-cedar-subtle">{emptyLabel}</span>;
  }

  return (
    <div className="flex flex-col gap-2">
      {Object.entries(data).map(([key, value]) => (
        <div key={key} className="flex flex-wrap items-start gap-2 text-xs">
          <span className="font-medium text-cedar-muted min-w-[76px] shrink-0">{key}:</span>
          <div className="flex-1 text-cedar-ink break-words">
            {renderValue(value, locale, onAudioPlay, key)}
          </div>
        </div>
      ))}
    </div>
  );
}

function renderValue(
  value: unknown,
  locale: Locale,
  onAudioPlay?: () => void,
  fieldKey?: string,
) {
  const isZh = locale === "zh-CN";
  if (value === null || value === undefined || value === "") {
    return <span className="text-cedar-subtle">—</span>;
  }
  if (typeof value === "boolean") {
    return (
      <Chip size="sm" variant="soft" color={value ? "success" : "default"}>
        {value ? (isZh ? "是" : "Yes") : isZh ? "否" : "No"}
      </Chip>
    );
  }
  if (typeof value === "number") {
    return <span className="font-medium tabular-nums">{value}</span>;
  }
  if (typeof value === "string") {
    if (isImageUrlString(value, fieldKey)) {
      return (
        <div className="flex flex-col gap-1.5 rounded-xl border border-[#e7e4f3] bg-cedar-bg p-2 max-w-sm">
          <img
            src={value}
            alt={fieldKey ?? "image"}
            loading="lazy"
            className="max-h-56 w-auto rounded-lg border border-cedar-separator object-contain bg-white"
          />
          <span className="truncate font-mono text-[10px] text-cedar-muted">{value}</span>
        </div>
      );
    }
    if (isAudioUrlString(value, fieldKey)) {
      return (
        <div className="flex flex-col gap-1.5 rounded-xl border border-[#e7e4f3] bg-cedar-bg px-3 py-2 w-full max-w-md">
          <div className="flex items-center gap-1.5 text-xs font-medium text-cedar-primary-hover">
            <AudioLines className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{value.split("/").pop() || value}</span>
          </div>
          <audio
            controls
            preload="none"
            src={value}
            onPlay={onAudioPlay}
            onSeeked={onAudioPlay}
            className="h-8 w-full"
          />
        </div>
      );
    }
    return <span className="whitespace-pre-wrap">{value}</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-cedar-subtle">—</span>;
    const isAudioListField = Boolean(fieldKey && /audio/i.test(fieldKey));
    return (
      <div className="flex flex-wrap gap-2">
        {value.map((item, idx) => {
          if (typeof item === "string") {
            if (isImageUrlString(item, fieldKey)) {
              return (
                <img
                  key={idx}
                  src={item}
                  alt={`${fieldKey ?? "image"}-${idx + 1}`}
                  loading="lazy"
                  className="max-h-40 w-auto rounded-lg border border-cedar-separator object-contain bg-white"
                />
              );
            }
            if (isAudioUrlString(item, isAudioListField ? "audio" : fieldKey)) {
              return (
                <div
                  key={idx}
                  className="flex flex-col gap-1 rounded-xl border border-[#e7e4f3] bg-cedar-bg px-3 py-2 w-full max-w-md"
                >
                  <div className="flex items-center gap-1.5 text-xs font-medium text-cedar-primary-hover">
                    <AudioLines className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">
                      #{idx + 1} · {item.split("/").pop() || item}
                    </span>
                  </div>
                  <audio
                    controls
                    preload="none"
                    src={item}
                    onPlay={onAudioPlay}
                    onSeeked={onAudioPlay}
                    className="h-8 w-full"
                  />
                </div>
              );
            }
            return (
              <Chip key={idx} size="sm" variant="soft">
                {item}
              </Chip>
            );
          }
          if (item && typeof item === "object") {
            const obj = item as Record<string, unknown>;
            if (obj.filename || obj.storage_key || obj.download_url || obj.url) {
              return renderMediaObject(obj, onAudioPlay, idx);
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
    if (obj.filename || obj.storage_key || obj.download_url || obj.url) {
      return renderMediaObject(obj, onAudioPlay);
    }
    // Dialogue graph summary
    if (Array.isArray(obj.nodes) && Array.isArray(obj.edges)) {
      return (
        <Chip size="sm" variant="soft" color="accent">
          <GitBranch className="mr-1 inline h-3 w-3" />
          {isZh
            ? `对话图 (${obj.nodes.length} 节点 · ${obj.edges.length} 连线)`
            : `Dialogue Graph (${obj.nodes.length} nodes · ${obj.edges.length} edges)`}
        </Chip>
      );
    }
    if (obj.graph && typeof obj.graph === "object") {
      return renderValue(obj.graph, locale, onAudioPlay, fieldKey);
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
