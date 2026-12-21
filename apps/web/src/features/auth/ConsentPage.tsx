import { useEffect, useRef, useState } from "react";
import { Eye, ShieldCheck } from "lucide-react";
import { fetchConsent, submitConsent } from "../../core/api/oauth";
import { CONSENT_DECISIONS, LOCALES, type ConsentDecision, type Locale } from "../../core/enums";
import { consentMessages } from "../../core/i18n/consent";
import type { ConsentDetails } from "../../core/types/oauth";

interface ConsentPageProps {
  path: string;
  locale: Locale;
  onLocaleChange: (locale: Locale) => void;
}

export function ConsentPage({ path, locale, onLocaleChange }: ConsentPageProps) {
  const text = consentMessages[locale];
  const [details, setDetails] = useState<ConsentDetails | null>(null);
  const [expired, setExpired] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const busy = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    fetchConsent(path, controller.signal).then(res => {
      if (controller.signal.aborted) return;
      if (!res.ok || !res.data) return setExpired(true);
      const remaining = Date.parse(res.data.expires_at) - Date.now();
      if (remaining <= 0) return setExpired(true);
      setDetails(res.data);
      timer = window.setTimeout(() => setExpired(true), remaining);
    }).catch(() => {
      if (!controller.signal.aborted) setExpired(true);
    });
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [path]);

  async function decide(decision: ConsentDecision) {
    if (!details || busy.current) return;
    busy.current = true;
    setSubmitting(true);
    try {
      const res = await submitConsent(path, { decision, user_id: details.user_id });
      if (!res.ok) {
        if (res.status >= 500) setUncertain(true);
        else setExpired(true);
        return;
      }
      window.location.replace(res.data.redirect_uri);
    } catch {
      // Never automatically replay a decision if its response was lost.
      setUncertain(true);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[radial-gradient(ellipse_at_top,_rgba(99,102,241,0.10),_transparent_60%),#faf9fc] px-4 py-8 text-cedar-ink">
      <section className="w-full max-w-lg rounded-3xl border border-cedar-border bg-white p-6 shadow-xl shadow-indigo-950/5 sm:p-8">
        <header className="mb-6 flex items-center gap-2">
          <img src="/favicon.svg" alt="" className="size-8" />
          <strong className="tracking-[0.14em]">CEDAR</strong>
          <button type="button" className="ml-auto rounded-lg border border-cedar-border px-3 py-1 text-sm text-cedar-muted"
            onClick={() => onLocaleChange(locale === LOCALES.EN ? LOCALES.ZH_CN : LOCALES.EN)}>
            {locale === LOCALES.EN ? "中文" : "EN"}
          </button>
        </header>
        {expired || uncertain ? (
          <div role="alert">
            <h1 className="text-xl font-semibold">{uncertain ? text.uncertain : text.unavailable}</h1>
            <p className="mt-3 text-sm text-cedar-muted">{uncertain ? text.reconnect : text.retry}</p>
          </div>
        ) : !details ? <p role="status">{text.loading}</p> : (
          <>
            <h1 className="text-2xl font-semibold">{text.title}</h1>
            <p className="mt-2 break-all text-sm text-cedar-muted">{text.account} <bdi className="font-medium text-cedar-ink">{details.username}</bdi></p>
            <p className="mt-6 break-words text-sm"><bdi className="font-semibold">{details.client_name}</bdi> (<bdi>{details.client_id}</bdi>) {text.request}</p>
            <div className="my-4 flex gap-3 rounded-2xl bg-cedar-primary-soft p-4 text-sm">
              <Eye aria-hidden className="size-5 shrink-0 text-cedar-primary-hover" />
              <div><strong>{text.read}</strong><p className="mt-1 leading-relaxed text-cedar-muted">{text.limits}</p>
                <code className="mt-1 block text-xs text-cedar-primary-hover">{details.scope}</code>
                <p className="mt-2 text-xs">{text.duration(details.grant_days)}</p>
              </div>
            </div>
            <dl className="grid gap-3 text-sm">
              <div><dt className="text-cedar-muted">{text.resource}</dt><dd dir="ltr" className="break-all">{details.resource}</dd></div>
              <div><dt className="text-cedar-muted">{text.callback}</dt><dd dir="ltr" className="break-all">{details.redirect_uri}</dd></div>
              <div className="flex gap-2"><dt className="text-cedar-muted">{text.expires}</dt><dd>{new Date(details.expires_at).toLocaleTimeString(locale)}</dd></div>
            </dl>
            <p className="mt-5 flex gap-2 text-xs leading-relaxed text-cedar-muted"><ShieldCheck aria-hidden className="size-4 shrink-0" />{text.trust}</p>
            <footer className="mt-6 flex gap-3">
              <button type="button" disabled={submitting} onClick={() => void decide(CONSENT_DECISIONS.DENY)}
                className="flex-1 rounded-xl border border-cedar-border py-3 text-sm font-semibold hover:bg-cedar-bg disabled:opacity-50">{text.deny}</button>
              <button type="button" disabled={submitting} onClick={() => void decide(CONSENT_DECISIONS.ALLOW)}
                className="flex-[2] rounded-xl bg-cedar-primary-hover py-3 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50">{submitting ? text.returning : text.allow}</button>
            </footer>
          </>
        )}
      </section>
    </main>
  );
}
