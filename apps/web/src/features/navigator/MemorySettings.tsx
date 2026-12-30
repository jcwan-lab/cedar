import { useState } from "react";
import { NavigatorError, type navigatorClient } from "../../core/api/navigator";
import type { Locale } from "../../core/enums";
import { navigatorText } from "../../core/i18n/navigator";
import type { Capabilities, Memory, Message } from "../../core/types/navigator";

type SettingsProps = {
  locale: Locale;
  caps: Capabilities;
  items: Memory[];
  workspaceName: string;
  request: ReturnType<typeof navigatorClient>;
  setEnabled: (enabled: boolean) => void;
  refresh: () => Promise<void>;
  fail: (error: unknown) => void;
};

export function MemorySettings({
  locale,
  caps,
  items,
  workspaceName,
  request,
  setEnabled,
  refresh,
  fail,
}: SettingsProps) {
  const t = navigatorText[locale];
  const [pending, setPending] = useState(false);
  const [edit, setEdit] = useState<{ id: string; value: string }>();
  const [error, setError] = useState("");
  async function change(action: () => Promise<void>) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      await action();
      setEdit(undefined);
      await refresh();
    } catch (err) {
      if (err instanceof NavigatorError && err.status === 422) setError(t.invalidNote);
      else if (err instanceof NavigatorError && err.status === 409) {
        setError(t.conflict);
        setEdit(undefined);
        await refresh().catch(fail);
      } else fail(err);
    } finally {
      setPending(false);
    }
  }

  async function update(item: Memory, value: string, enabled: boolean) {
    await request("memories/" + item.id, "PATCH", {
      key: item.key,
      topic: item.topic,
      version: item.version,
      importance: item.importance ?? 50,
      expires_at: item.expires_at,
      source_id: value === item.value ? item.source_id : null,
      confirmed: true,
      value,
      enabled,
    });
  }

  return (
    <section aria-busy={pending}>
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-semibold">{t.longTerm}</h2>
        <button
          type="button"
          role="switch"
          aria-checked={caps.memory_enabled}
          aria-label={t.longTerm}
          disabled={pending}
          className={`flex h-6 w-11 items-center rounded-full p-1 ${caps.memory_enabled ? "justify-end bg-violet-600" : "bg-slate-400"}`}
          onClick={() =>
            void change(async () => {
              const result = await request<{ enabled: boolean }>("memory-settings", "PUT", {
                enabled: !caps.memory_enabled,
              });
              setEnabled(result.enabled);
            })
          }
        >
          <span className="size-4 rounded-full bg-white shadow-sm" />
        </button>
      </div>
      <p className="mt-2 text-xs leading-5 text-cedar-muted">
        {caps.memory_enabled ? t.memoryHelp : t.memoryOff}
      </p>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <h3 className="text-sm font-semibold">
          {t.savedMemories} · {items.length}/100
        </h3>
        {items.length > 0 && (
          <button
            className="nav-link"
            disabled={pending}
            onClick={() => {
              if (window.confirm(t.clearConfirm))
                void change(async () => {
                  await request("memories/clear", "POST", {
                    confirmed: true,
                    versions: Object.fromEntries(items.map((item) => [item.id, item.version])),
                  });
                });
            }}
          >
            {t.clearAll}
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
      {!items.length && <p className="mt-4 text-sm text-cedar-muted">{t.noMemories}</p>}
      {items.map((item) => {
        const expired = item.expires_at && Date.parse(item.expires_at) <= Date.now();
        return (
          <div key={item.id} className="nav-card">
            <p className="mb-1 text-xs text-cedar-muted">
              {item.topic === "workspace" ? workspaceName : (caps.topics[item.topic] ?? item.topic)}
              {item.key !== "note" && " · " + t.preferences[item.key]}
              {expired && " · " + t.expired}
            </p>
            {edit?.id === item.id ? (
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  if (edit.value.trim()) void change(() => update(item, edit.value.trim(), item.enabled));
                }}
              >
                {item.key === "note" ? (
                  <textarea
                    className="nav-param"
                    aria-label={t.edit}
                    rows={3}
                    maxLength={256}
                    value={edit.value}
                    onChange={(event) => setEdit({ id: item.id, value: event.target.value })}
                  />
                ) : (
                  <select
                    className="nav-param"
                    aria-label={t.edit}
                    value={edit.value}
                    onChange={(event) => setEdit({ id: item.id, value: event.target.value })}
                  >
                    {caps.preferences[item.key].map((value) => (
                      <option key={value}>{value}</option>
                    ))}
                  </select>
                )}
                <div className="mt-2 flex gap-4">
                  <button className="nav-link" disabled={pending || !edit.value.trim()}>
                    {t.save}
                  </button>
                  <button
                    type="button"
                    className="nav-link"
                    disabled={pending}
                    onClick={() => {
                      setEdit(undefined);
                      setError("");
                    }}
                  >
                    {t.back}
                  </button>
                </div>
              </form>
            ) : (
              <>
                <p className="text-sm">{item.value}</p>
                <div className="mt-2 flex gap-4">
                  {item.key !== "language" && !expired && (
                    <>
                      <button
                        className="nav-link"
                        disabled={pending}
                        onClick={() => setEdit({ id: item.id, value: item.value })}
                      >
                        {t.edit}
                      </button>
                      <button
                        className="nav-link"
                        disabled={pending}
                        onClick={() => void change(() => update(item, item.value, !item.enabled))}
                      >
                        {item.enabled ? t.disable : t.enable}
                      </button>
                    </>
                  )}
                  <button
                    className="nav-link"
                    disabled={pending}
                    onClick={() => {
                      if (window.confirm(t.clear))
                        void change(async () => {
                          await request(`memories/${item.id}?version=${item.version}`, "DELETE");
                        });
                    }}
                  >
                    {t.remove}
                  </button>
                </div>
              </>
            )}
          </div>
        );
      })}
    </section>
  );
}

interface SuggestionProps {
  locale: Locale;
  proposal: NonNullable<Message["evidence"]["memory_proposal"]>;
  scope: string;
  onDecide: (confirmed: boolean) => Promise<void>;
  fail: (error: unknown) => void;
}

export function MemorySuggestion({ locale, proposal, scope, onDecide, fail }: SuggestionProps) {
  const t = navigatorText[locale];
  const [pending, setPending] = useState(false);
  async function decide(confirmed: boolean) {
    if (pending) return;
    setPending(true);
    try {
      await onDecide(confirmed);
    } catch (err) {
      fail(err);
    } finally {
      setPending(false);
    }
  }
  return (
    <div className="nav-card">
      <p className="text-sm font-semibold">{t.proposal}</p>
      <p className="my-2 text-sm">{proposal.quote}</p>
      <p className="text-xs leading-5 text-cedar-muted">
        {scope} · {t.memoryHelp}
      </p>
      <div className="mt-3 flex items-center gap-4">
        <button
          className="rounded-full bg-violet-600 px-3 py-1 text-sm text-white"
          disabled={pending}
          onClick={() => void decide(true)}
        >
          {t.remember}
        </button>
        <button className="nav-link" disabled={pending} onClick={() => void decide(false)}>
          {t.dismiss}
        </button>
      </div>
    </div>
  );
}
