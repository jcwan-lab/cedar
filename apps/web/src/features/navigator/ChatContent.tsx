import { Check, Copy, Square } from "lucide-react";
import { lazy, memo, Suspense, useEffect, useRef, useState } from "react";
import type { Locale } from "../../core/enums";
import { navigatorText } from "../../core/i18n/navigator";

const MarkdownText = lazy(() => import("./MarkdownText"));

export const Answer = memo(function Answer({ text, language }: { text: string; language?: Locale | null }) {
  return (
    <div className="nav-markdown" lang={language ?? undefined}>
      <Suspense fallback={<span className="whitespace-pre-wrap">{text}</span>}>
        <MarkdownText text={text} />
      </Suspense>
    </div>
  );
});

export function UserMessage({ text }: { text: string }) {
  return <article className="nav-question" dir="auto">{text}</article>;
}

export function CopyAnswer({ text, locale }: { text: string; locale: Locale }) {
  const t = navigatorText[locale];
  const [status, setStatus] = useState<"copy" | "copied" | "copyFailed">("copy");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("copied");
    } catch {
      setStatus("copyFailed");
    }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setStatus("copy"), 2000);
  }
  return (
    <>
      <button type="button" className="nav-icon" title={t[status]} aria-label={t[status]} onClick={copy}>
        {status === "copied" ? <Check size={14} /> : <Copy size={14} />}
      </button>
      <span role="status" className={status === "copyFailed" ? "" : "sr-only"}>
        {status !== "copy" && t[status]}
      </span>
    </>
  );
}

export function Activity({ stage, locale, stopping }: { stage: string; locale: Locale; stopping: boolean }) {
  const t = navigatorText[locale];
  const label = stopping ? t.stopping : t.progress[stage as keyof typeof t.progress] ?? t.loading;
  return (
    <div className="nav-working" role="status" aria-atomic="true">
      <span className="nav-pulse" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function StopButton({ locale, disabled, stop }: { locale: Locale; disabled: boolean; stop: () => void }) {
  const label = navigatorText[locale].stop;
  return (
    <button type="button" className="nav-submit nav-stop" disabled={disabled} title={label} aria-label={label} onClick={stop}>
      <Square size={12} fill="currentColor" />
    </button>
  );
}
