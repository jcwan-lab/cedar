import { useEffect, useState } from "react";
import { KeyRound, RefreshCw, ShieldCheck } from "lucide-react";
import { fetchGrants, revokeGrant } from "../../core/api/oauth";
import { LOCALES, type Locale } from "../../core/enums";
import { grantMessages } from "../../core/i18n/grants";
import type { UserProfile } from "../../core/types/access";
import type { GrantSummary } from "../../core/types/oauth";

interface GrantsPageProps {
  user: UserProfile;
  locale: Locale;
  onLocaleChange: (locale: Locale) => void;
}

export function GrantsPage({ user, locale, onLocaleChange }: GrantsPageProps) {
  const text = grantMessages[locale];
  const [items, setItems] = useState<GrantSummary[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [query, setQuery] = useState({ offset: 0 });
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [success, setSuccess] = useState(false);
  const date = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "medium" });

  useEffect(() => {
    const controller = new AbortController();
    fetchGrants(query.offset, controller.signal).then(response => {
      if (controller.signal.aborted) return;
      if (!response.ok || response.data?.user_id !== user.id) {
        setError(true);
        return;
      }
      const { items, next_offset } = response.data;
      setItems(prev => query.offset ? [...prev, ...items.filter(item => !prev.some(row => row.id === item.id))] : items);
      setNext(next_offset);
    }).catch(() => {
      if (!controller.signal.aborted) setError(true);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [query, user.id]);

  function load(offset: number) {
    setLoading(true);
    setError(false);
    setSelected(null);
    setQuery({ offset });
  }

  async function revoke(id: string) {
    if (busy || selected !== id) return;
    setBusy(true);
    try {
      const result = await revokeGrant(id);
      if (!result.ok) {
        setError(true);
        return;
      }
      setSuccess(true);
      setItems([]);
      load(0);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const disabled = loading || busy;
  return (
    <main className="min-h-screen bg-cedar-bg px-4 py-8 text-cedar-ink sm:py-14">
      <div className="mx-auto max-w-2xl">
        <header className="flex items-center gap-2">
          <img src="/favicon.svg" className="size-8" alt="" />
          <strong className="tracking-[0.14em]">CEDAR</strong>
          <button className="ml-auto rounded-lg border border-cedar-border bg-white px-3 py-1 text-sm"
            onClick={() => onLocaleChange(locale === LOCALES.EN ? LOCALES.ZH_CN : LOCALES.EN)}>
            {locale === LOCALES.EN ? "中文" : "EN"}
          </button>
        </header>
        <div className="mb-2 mt-8 flex items-center justify-between">
          <h1 className="text-2xl font-semibold">{text.title}</h1>
          <button disabled={disabled} className="flex items-center gap-1 text-sm text-cedar-primary-hover disabled:opacity-50"
            onClick={() => { setSuccess(false); load(0); }}><RefreshCw className="size-4" />{text.refresh}</button>
        </div>
        <p className="break-all text-sm">{text.account} <bdi className="font-semibold">{user.username}</bdi></p>
        <p className="mb-5 mt-2 text-sm leading-relaxed text-cedar-muted">{text.description}</p>
        {error ? <p role="alert" className="text-sm text-red-700">{text.failure}</p> : (
          <>
            {success && <p role="status" className="mb-4 flex items-center gap-2 text-sm text-emerald-700"><ShieldCheck className="size-5" />{text.success}</p>}
            {!loading && !items.length && <p className="rounded-2xl border border-cedar-border bg-white p-8 text-center text-cedar-muted">{text.empty}</p>}
            <ul className="space-y-4">
              {items.map(item => (
                <li key={item.id} className="rounded-2xl border border-cedar-border bg-white p-5 shadow-sm">
                  <div className="flex items-start gap-3">
                    <div className="rounded-xl bg-cedar-primary-soft p-2 text-cedar-primary-hover"><KeyRound className="size-5" /></div>
                    <div className="min-w-0 flex-1 break-all">
                      <h2 className="font-semibold"><bdi>{item.client_name}</bdi></h2>
                      <p className="text-xs text-cedar-muted"><bdi>{item.client_id}</bdi></p>
                    </div>
                    <button disabled={disabled} aria-expanded={selected === item.id}
                      onClick={() => { setSuccess(false); setSelected(item.id); }}
                      className="rounded-lg border border-red-200 px-3 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-50">{text.revoke}</button>
                  </div>
                  <div className="my-4 flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-md bg-cedar-primary-soft px-2 py-1 text-cedar-primary-hover">{text.read} · {item.scope}</span>
                    {!item.client_enabled && <span className="text-amber-700">{text.disabled}</span>}
                    <span className="break-all">{item.resource}</span>
                  </div>
                  <dl className="grid gap-2 border-t border-cedar-border pt-3 text-sm sm:grid-cols-2">
                    <div><dt className="text-xs text-cedar-muted">{text.since}</dt><dd>{date.format(new Date(item.created_at))}</dd></div>
                    <div><dt className="text-xs text-cedar-muted">{text.until}</dt><dd>{date.format(new Date(item.expires_at))}</dd></div>
                    <div className="col-span-full flex gap-2 break-all text-xs text-cedar-muted">
                      <dt className="shrink-0">{text.reference}</dt><dd>{item.id}</dd>
                    </div>
                  </dl>
                  {selected === item.id && <section className="mt-4 rounded-xl bg-red-50 p-4 text-sm">
                    <h3 className="font-semibold">{text.question}</h3>
                    <p className="mt-1 text-cedar-muted">{text.warning}</p>
                    <div className="mt-4 flex justify-end gap-3">
                      <button disabled={busy} onClick={() => setSelected(null)} className="px-3 py-2">{text.cancel}</button>
                      <button disabled={busy} onClick={() => void revoke(item.id)} className="rounded-xl bg-red-700 px-4 py-2 text-white">{busy ? text.busy : text.confirm}</button>
                    </div>
                  </section>}
                </li>
              ))}
            </ul>
            {loading ? <p role="status" className="mt-4 text-sm">{text.loading}</p> : next !== null &&
              <button className="mt-4 text-sm text-cedar-primary-hover" disabled={busy} onClick={() => load(next)}>{text.more}</button>}
          </>
        )}
      </div>
    </main>
  );
}
