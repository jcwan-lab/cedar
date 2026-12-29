import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUp,
  Compass,
  History,
  Plus,
  Settings2,
  Square,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { navigationQuery } from "../../core/navigation/navigator";
import { NavigatorError, navigatorClient } from "../../core/api/navigator";
import type { Locale } from "../../core/enums";
import type { Destination, Feedback } from "../../core/enums/navigator";
import { navigatorText } from "../../core/i18n/navigator";
import type {
  Action,
  Capabilities,
  Conversation,
  EvaluationSelection,
  Memory,
  Message,
  Run,
  Resource,
} from "../../core/types/navigator";
import { useAsyncJobs } from "../jobs/AsyncJobsContext";
import { WriteCard, operationTitle } from "./WriteCard";
import type { Draft } from "../../core/types/navigator";
import "./Navigator.css";

interface Props {
  workspace: string;
  workspaceName: string;
  pageName: string;
  locale: Locale;
  collapsed: boolean;
  page: Destination | null;
  selection: EvaluationSelection | null;
  versionId: string | null;
  navigate: (action: Action) => boolean;
}

export function Navigator({
  workspace,
  workspaceName,
  pageName,
  locale,
  collapsed,
  page,
  selection,
  versionId,
  navigate,
}: Props) {
  const t = navigatorText[locale];
  const request = useMemo(() => navigatorClient(workspace), [workspace]);
  const { openTimeline } = useAsyncJobs();
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"chat" | "history" | "memory">("chat");
  const [caps, setCaps] = useState<Capabilities>();
  const [thread, setThread] = useState<Conversation>();
  const [threads, setThreads] = useState<Conversation[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [draft, setDraft] = useState("");
  const [ignore, setIgnore] = useState(false);
  const [attach, setAttach] = useState(true);
  const [pending, setPending] = useState<{ path: string; text: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [topic, setTopic] = useState("workspace");
  const [suggestedMetric, setSuggestedMetric] = useState<string>();
  const [consent, setConsent] = useState(false);
  const [progress, setProgress] = useState("");
  const [retry, setRetry] = useState<{ id: string; text: string }>();
  const [historyMore, setHistoryMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [rated, setRated] = useState<string>();
  const input = useRef<HTMLTextAreaElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  const sending = useRef(false);

  function close() {
    setOpen(false);
    setSuggestedMetric(undefined);
    setConsent(false);
    trigger.current?.focus();
  }

  function fail(err: unknown) {
    const code = err instanceof NavigatorError ? err.status : 0;
    if ([401, 403, 404, 409].includes(code)) {
      setThread(undefined);
      setMessages([]);
      setThreads([]);
      setMemories([]);
      setError(code === 409 ? t.conflict : t.denied);
    } else setError(t.error);
  }

  async function perform(action: () => Promise<void>) {
    try {
      await action();
    } catch (err) {
      fail(err);
    }
  }

  useEffect(() => {
    alive.current = true;
    const key = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (open) close();
        else setOpen(true);
      }
      if (open && event.key === "Escape") close();
    };
    window.addEventListener("keydown", key);
    return () => {
      alive.current = false;
      window.removeEventListener("keydown", key);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    setCaps(undefined);
    request<Capabilities>(
      `capabilities?language=${locale}${page ? "&page=" + page : ""}`,
      "GET",
      undefined,
      abort.signal,
    )
      .then((data) => {
        if (!abort.signal.aborted) setCaps(data);
      })
      .catch((err) => {
        if (!abort.signal.aborted) fail(err);
      });
    return () => abort.abort();
  }, [open, request, page, locale]);

  useEffect(() => {
    if (!open || !thread || busy || view !== "chat") return;
    const abort = new AbortController();
    const refresh = () => {
      if (sending.current || document.hidden) return;
      request<Message[]>("conversations/" + thread.id + "/messages", "GET", undefined, abort.signal)
        .then((items) => {
          if (!abort.signal.aborted && !sending.current) setMessages(items);
        })
        .catch((err) => {
          if (!abort.signal.aborted) fail(err);
        });
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      abort.abort();
      window.removeEventListener("focus", refresh);
    };
  }, [open, request, view, thread?.id, busy]);

  useEffect(() => {
    setAttach(true);
  }, [selection?.task_id, selection?.attempt_id, versionId]);
  useEffect(() => {
    if (open && view === "chat") {
      if (!messages.length || !draft) input.current?.focus();
      end.current?.scrollIntoView({ block: "nearest" });
    }
  }, [open, view, messages.at(-1)?.id, pending]);

  useEffect(() => {
    if (!pending) return;
    let stopped = false;
    async function poll() {
      if (!pending || stopped) return;
      try {
        const status = await request<Run>(pending.path);
        if (stopped) return;
        if (!["running", "pending"].includes(status.state)) return;
        setProgress(t.progress[status.stage as keyof typeof t.progress] ?? t.loading);
      } catch {
        return;
      }
      if (!stopped) timer = window.setTimeout(poll, 800);
    }
    let timer = window.setTimeout(poll, 400);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [pending, request, locale]);

  async function load(id: string) {
    const path = "conversations/" + id;
    const [current, items] = await Promise.all([
      request<Conversation>(path),
      request<Message[]>(path + "/messages"),
    ]);
    if (!alive.current) return;
    setThread(current);
    setConsent(false);
    setMessages(items);
    setRetry(undefined);
    if (current.active_request && !sending.current) {
      const path = "conversations/" + id + "/requests/" + current.active_request;
      const text = items.find((item) => item.request_id === current.active_request)?.text ?? "";
      setPending({ path, text });
      setBusy(true);
      setView("chat");
      try {
        let state = await request<Run>(path);
        while (alive.current && ["pending", "running"].includes(state.state)) {
          await new Promise((resolve) => setTimeout(resolve, 800));
          state = await request<Run>(path);
        }
        if (alive.current) {
          await load(id);
          if (state.state !== "completed") setRetry({ id: current.active_request, text });
        }
      } finally {
        setPending(undefined);
        setBusy(false);
      }
      return;
    }
    setView("chat");
    setError("");
    setDraft("");
  }

  async function send(
    value: string,
    extra?: { draft?: Draft; choice?: string; position?: number; next_page?: boolean; retry_of?: string },
  ) {
    const text = value.trim();
    if (!text || sending.current || !caps) return;
    if (Array.from(text).length > 4000) {
      setError(
        locale === "zh-CN"
          ? "单条消息最多 4,000 个字符，请分段发送。"
          : "Split your message into parts of up to 4,000 characters.",
      );
      return;
    }
    const metric = text.match(/(?<![a-z])(wer|cer|accuracy)(?![a-z])/i)?.[1];
    if (
      !ignore &&
      !extra &&
      metric &&
      /记住|以后.*(?:先看|优先|先展示)|remember|always (show|prefer)/i.test(text)
    ) {
      const choice = caps.preferences.metric.find((item) => item.toLowerCase() === metric.toLowerCase());
      if (choice) {
        await perform(async () => {
          await switchView("memory");
          setTopic("workspace");
          setSuggestedMetric(choice);
          setConsent(false);
          setDraft("");
        });
        return;
      }
    }
    sending.current = true;
    setRetry(undefined);
    setProgress("");
    setBusy(true);
    setError("");
    setDraft("");
    try {
      const current = thread ?? (await request<Conversation>("conversations", "POST"));
      if (!alive.current) return;
      setThread(current);
      const path = "conversations/" + current.id;
      const request_id = crypto.randomUUID();
      const status = path + "/requests/" + request_id;
      setPending({ path: status, text });
      const body = {
        request_id,
        text,
        version: current.version,
        language: locale,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        page: page
          ? {
              page,
              ...(page === "evaluations" && attach && selection ? selection : {}),
              ...(page === "datasets" && attach && versionId ? { version_id: versionId } : {}),
            }
          : null,
        ignore_memory: ignore,
        allow_model: !extra?.draft && consent && caps.model_enabled,
        ...extra,
      };
      setIgnore(false);
      setConsent(false);
      let run: Run;
      try {
        run = await request<Run>(path + "/messages", "POST", body);
      } catch (err) {
        if (err instanceof NavigatorError && err.status < 500) throw err;
        run = await request<Run>(status);
      }
      while (alive.current && (run.state === "pending" || run.state === "running")) {
        await new Promise((resolve) => setTimeout(resolve, 800));
        run = await request<Run>(status);
      }
      if (!alive.current) return;
      await load(current.id);
      if (run.fallback) setError(t.fallback);
      if (run.state !== "completed") {
        setRetry({ id: request_id, text });
        setDraft(text);
        if (run.state !== "cancelled") setError(t.error);
      }
    } catch (err) {
      if (extra?.draft && err instanceof NavigatorError && [400, 422].includes(err.status)) {
        setError(
          locale === "zh-CN"
            ? "本步参数未通过校验，请修改后重新预览。已完成的操作保持不变。"
            : "Check this step’s fields and preview again. Completed actions are unchanged.",
        );
      } else {
        if (!extra?.draft) setDraft(text);
        fail(err);
      }
    } finally {
      sending.current = false;
      setBusy(false);
      setPending(undefined);
    }
  }

  async function reviewNote(message: Message) {
    const source = messages.find((item) => item.role === "user" && item.request_id === message.request_id);
    if (!source || message.evidence.memory_action === "forget_memory") {
      await switchView("memory");
      return;
    }
    const zh = locale === "zh-CN";
    const candidate = window
      .prompt(
        zh ? "核对长期偏好，勿填写私密资料" : "Review the preference. Exclude sensitive data.",
        source.text,
      )
      ?.trim();
    if (!candidate) return;
    const existing = (await request<Memory[]>("memories")).find(
      (x) => x.topic === "workspace" && x.key === "note",
    );
    if (!window.confirm([workspaceName, t.confirm, existing?.value, candidate].filter(Boolean).join(" · ")))
      return;
    await request(existing ? "memories/" + existing.id : "memories", existing ? "PATCH" : "POST", {
      key: "note",
      topic: "workspace",
      confirmed: true,
      version: existing?.version,
      value: candidate,
      source_id: source.text.includes(candidate) ? source.id : null,
    });
    setTopic("workspace");
    await switchView("memory");
  }

  async function switchView(next: typeof view) {
    setError("");
    setSuggestedMetric(undefined);
    if (next === "history") {
      const items = await request<Conversation[]>("conversations");
      setThreads(items);
      setOffset(items.length);
      setHistoryMore(items.length === 30);
    }
    if (next === "memory") setMemories(await request<Memory[]>("memories"));
    setView(next);
  }

  function resourceAction(item: Resource): Action {
    switch (item.kind) {
      case "assignment":
        return { kind: "project", destination: "tasks", id: item.id };
      case "project":
        return { kind: "project", destination: "projects", id: item.id };
      case "task":
        return { kind: "task", destination: "tasks", id: item.id };
      case "job":
        return { kind: "job", destination: "jobs", id: item.id };
      case "dataset":
        return { kind: "dataset", destination: "datasets", id: item.id };
      case "version":
        return { kind: "version", destination: "datasets", version: item.id };
    }
  }

  async function follow(message: Message, action: Action) {
    if (!thread) return;
    const state = await request<Run>(`conversations/${thread.id}/requests/${message.request_id}`);
    if (!alive.current || state.answer?.id !== message.id) throw new NavigatorError(404);
    if (!action || navigationQuery(action) === null) throw new NavigatorError(404);
    let accepted = true;
    if (action.destination === "jobs") {
      openTimeline(action.kind === "job" ? action.id : null);
    } else accepted = navigate(action);
    if (accepted) close();
    else input.current?.focus();
    const endpoint = `conversations/${thread.id}/requests/${message.request_id}/feedback`;
    if (!accepted) await request(endpoint, "PUT", { navigation: "blocked" });
    else {
      const expected = action.destination === "jobs" ? window.location.search : navigationQuery(action);
      const marker =
        action.kind === "feature"
          ? null
          : action.kind === "version"
            ? action.version
            : "id" in action
              ? action.id
              : action.attempt;
      const pageAtClick = window.location.pathname.slice(1);
      for (let i = 0; i < 40 && alive.current && window.location.search === expected; i++) {
        await new Promise((resolve) => setTimeout(resolve, 100));
        if (
          !alive.current ||
          window.location.search !== expected ||
          window.location.pathname.slice(1) !== pageAtClick
        )
          return;
        const arrived = marker
          ? (document.getElementById("nav-target-" + marker) ?? document.getElementById("queue-" + marker))
          : action.destination === "jobs"
            ? document.getElementById("nav-timeline")
            : document.querySelector("main[data-cedar-page]")?.getAttribute("data-cedar-page") ===
              pageAtClick;
        if (arrived) {
          if (action.kind === "job" && arrived instanceof HTMLElement)
            arrived.scrollIntoView({ block: "center" });
          await request(endpoint, "PUT", { navigation: "arrived" });
          return;
        }
      }
      if (alive.current) await request(endpoint, "PUT", { navigation: "unavailable" });
    }
  }

  async function rate(message: Message, feedback: Feedback) {
    if (!thread) return;
    await request(`conversations/${thread.id}/requests/${message.request_id}/feedback`, "PUT", { feedback });
    setRated(message.id);
  }

  function reset() {
    setSuggestedMetric(undefined);
    setRetry(undefined);
    setConsent(false);
    setThread(undefined);
    setMessages([]);
    setDraft("");
    setView("chat");
    setError("");
    setIgnore(false);
  }

  return (
    <>
      <button
        ref={trigger}
        type="button"
        title="CEDAR Navigator · ⌘/Ctrl K"
        aria-label="CEDAR Navigator"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-cedar-primary/10 p-2.5 text-sm font-semibold text-cedar-primary hover:bg-cedar-primary/15"
      >
        <Compass size={17} />
        {!collapsed && (
          <>
            Navigator <kbd className="ml-auto text-[10px] opacity-70">Ctrl K</kbd>
          </>
        )}
      </button>
      {open && (
        <>
          <button aria-label={t.close} className="fixed inset-0 z-50 bg-black/20 md:hidden" onClick={close} />
          <aside className="cedar-nav" aria-label="CEDAR Navigator">
            <header className="flex items-center gap-1 border-b border-cedar-border px-4 py-3">
              <Compass className="mr-1 text-cedar-primary" size={20} />
              <strong className="mr-auto text-base">Navigator</strong>
              <button
                className="nav-icon"
                title={t.newChat}
                aria-label={t.newChat}
                disabled={busy}
                onClick={reset}
              >
                <Plus size={18} />
              </button>
              {(["history", "memory"] as const).map((key) => (
                <button
                  key={key}
                  className="nav-icon"
                  aria-pressed={view === key}
                  disabled={busy}
                  title={key === "history" ? t.past : t.memory}
                  aria-label={key === "history" ? t.past : t.memory}
                  onClick={() => void perform(() => switchView(view === key ? "chat" : key))}
                >
                  {key === "history" ? <History size={18} /> : <Settings2 size={18} />}
                </button>
              ))}
              <button className="nav-icon" title={t.close} aria-label={t.close} onClick={close}>
                <X size={18} />
              </button>
            </header>
            <div className="flex gap-2 border-b border-cedar-border px-5 py-2 text-xs text-cedar-muted">
              <span className="truncate">{workspaceName}</span>
              {pageName && (
                <>
                  <span aria-hidden="true">/</span>
                  <span className="shrink-0">{pageName}</span>
                </>
              )}
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-5">
              {view !== "chat" && (
                <button
                  className="nav-link mb-3"
                  onClick={() => {
                    setSuggestedMetric(undefined);
                    setView("chat");
                  }}
                >
                  ← {t.back}
                </button>
              )}
              {view === "history" && (
                <>
                  <h2 className="font-semibold">{t.past}</h2>
                  {!threads.length && <p className="mt-3 text-cedar-muted">{t.empty}</p>}
                  {historyMore && (
                    <button
                      className="nav-link"
                      onClick={() =>
                        void perform(async () => {
                          const items = await request<Conversation[]>("conversations?offset=" + offset);
                          setThreads((old) => [...old, ...items]);
                          setHistoryMore(items.length === 30);
                          setOffset(offset + items.length);
                        })
                      }
                    >
                      {t.more}
                    </button>
                  )}
                  {threads.map((item) => (
                    <div key={item.id} className="nav-card">
                      <button
                        className="w-full truncate text-left font-semibold"
                        onClick={() => void perform(() => load(item.id))}
                      >
                        {item.title || t.newChat}
                      </button>
                      <div className="mt-1 flex items-center gap-3">
                        <span className="mr-auto text-xs text-cedar-muted">
                          {new Date(item.updated_at).toLocaleString(locale)}
                        </span>
                        <button
                          className="nav-link"
                          onClick={() =>
                            void perform(async () => {
                              const title = window.prompt(t.rename, item.title)?.trim();
                              if (!title) return;
                              const updated = await request<Conversation>(
                                "conversations/" + item.id,
                                "PATCH",
                                {
                                  title,
                                  version: item.version,
                                },
                              );
                              if (thread?.id === item.id) setThread(updated);
                              await switchView("history");
                            })
                          }
                        >
                          {t.rename}
                        </button>
                        <button
                          className="nav-link"
                          onClick={() =>
                            void perform(async () => {
                              if (!window.confirm(t.deleteChat)) return;
                              await request("conversations/" + item.id, "DELETE");
                              if (thread?.id === item.id) reset();
                              await switchView("history");
                            })
                          }
                        >
                          {t.remove}
                        </button>
                      </div>
                    </div>
                  ))}
                </>
              )}
              {view === "memory" && (
                <>
                  <h2 className="font-semibold">
                    {t.memory} · {memories.length}/100
                  </h2>
                  <label className="my-3 block text-xs text-cedar-muted">
                    {locale === "zh-CN" ? "适用范围" : "Applies to"}
                    <select
                      value={topic}
                      className="mt-1 w-full rounded-lg border border-cedar-border p-2"
                      onChange={(event) => {
                        setSuggestedMetric(undefined);
                        setTopic(event.target.value);
                      }}
                    >
                      <option value="workspace">
                        {workspaceName} · {locale === "zh-CN" ? "默认" : "Default"}
                      </option>
                      {Object.entries(caps?.topics ?? {}).map(([id, title]) => (
                        <option key={id} value={id}>
                          {title}
                          {memories.some((m) => m.topic === id) ? " ✓" : ""}
                        </option>
                      ))}
                      {caps &&
                        [...new Set(memories.map((m) => m.topic))]
                          .filter((id) => id !== "workspace" && !caps.topics[id])
                          .map((id) => (
                            <option key={id} value={id}>
                              {locale === "zh-CN" ? "已失效" : "Unavailable"} · {id}
                            </option>
                          ))}
                    </select>
                  </label>
                  {memories.length > 0 && (
                    <button
                      className="nav-link"
                      onClick={() =>
                        void perform(async () => {
                          if (!window.confirm(t.clearConfirm)) return;
                          await request("memories/clear", "POST", {
                            confirmed: true,
                            versions: Object.fromEntries(memories.map((m) => [m.id, m.version])),
                          });
                          await switchView("memory");
                        })
                      }
                    >
                      {t.clearAll}
                    </button>
                  )}
                  {caps &&
                    Object.entries({ ...caps.preferences, note: [] as string[] })
                      .filter(
                        ([key]) =>
                          key !== "language" ||
                          memories.some((m) => m.topic === topic && m.key === "language"),
                      )
                      .map(([key, choices]) => {
                        const existing = memories.find((m) => m.key === key && m.topic === topic);
                        async function save(value: string, enabled = true, expires = existing?.expires_at) {
                          if (
                            !window.confirm(
                              [
                                t.confirm,
                                workspaceName,
                                caps?.topics[topic],
                                t.preferences[key as Memory["key"]],
                                existing?.value,
                                value,
                                enabled ? t.enable : t.disable,
                                expires ? new Date(expires).toLocaleString(locale) : "",
                              ]
                                .filter(Boolean)
                                .join(" · "),
                            )
                          )
                            return;
                          await request(
                            existing ? "memories/" + existing.id : "memories",
                            existing ? "PATCH" : "POST",
                            {
                              key,
                              topic,
                              value,
                              enabled,
                              confirmed: true,
                              version: existing?.version,
                              expires_at: expires,
                            },
                          );
                          await switchView("memory");
                        }
                        return (
                          <div key={key} className="nav-card">
                            {existing && (
                              <time
                                className="block mb-2 text-xs text-cedar-muted"
                                dateTime={existing.updated_at}
                              >
                                {locale === "zh-CN" ? "上次确认" : "Last confirmed"} ·{" "}
                                {new Date(existing.updated_at).toLocaleString(locale)}
                              </time>
                            )}
                            {key === "metric" && suggestedMetric && (
                              <div className="mb-3 rounded-xl bg-cedar-primary/10 p-3">
                                <p>
                                  {workspaceName} · {t.preferences.metric}
                                </p>
                                <strong>
                                  {existing?.value ?? "—"} → {suggestedMetric}
                                </strong>
                                <div className="mt-2 flex gap-4">
                                  <button
                                    className="nav-link"
                                    onClick={() => void perform(() => save(suggestedMetric))}
                                  >
                                    {t.save}
                                  </button>
                                  <button className="nav-link" onClick={() => setSuggestedMetric(undefined)}>
                                    {t.stop}
                                  </button>
                                </div>
                              </div>
                            )}
                            <label className="flex items-center justify-between">
                              {t.preferences[key as Memory["key"]]}
                              {key === "note" ? (
                                <button
                                  className="nav-link"
                                  onClick={() => {
                                    const text = window.prompt(
                                      locale === "zh-CN"
                                        ? "填写长期偏好，例如「我习惯优先看 WER」。请勿填写敏感内容。"
                                        : "Describe a preference, e.g. “I prefer WER”. Avoid sensitive data.",
                                      existing?.value ?? "",
                                    );
                                    if (text?.trim()) void perform(() => save(text.trim()));
                                  }}
                                >
                                  {existing?.value || t.save}
                                </button>
                              ) : (
                                <select
                                  disabled={key === "language"}
                                  className="rounded-lg border border-cedar-border p-1"
                                  value={existing?.value ?? ""}
                                  onChange={(event) => void perform(() => save(event.target.value))}
                                >
                                  <option value="" disabled>
                                    —
                                  </option>
                                  {choices.map((v) => (
                                    <option key={v} value={v}>
                                      {v === "zh-CN" ? t.language : v === "en" ? "English" : v}
                                    </option>
                                  ))}
                                </select>
                              )}
                            </label>
                            {existing && (
                              <label className="mt-2 block text-xs text-cedar-muted">
                                {t.expires}{" "}
                                {existing.expires_at && Date.parse(existing.expires_at) <= Date.now()
                                  ? t.expired
                                  : ""}
                                <input
                                  type="datetime-local"
                                  className="ml-2"
                                  value={
                                    existing.expires_at
                                      ? new Date(
                                          Date.parse(existing.expires_at) -
                                            new Date(existing.expires_at).getTimezoneOffset() * 60000,
                                        )
                                          .toISOString()
                                          .slice(0, 16)
                                      : ""
                                  }
                                  onChange={(e) => {
                                    const date = e.currentTarget.value;
                                    if (!date || Number.isFinite(Date.parse(date)))
                                      void perform(() =>
                                        save(
                                          existing.value,
                                          existing.enabled,
                                          date ? new Date(date).toISOString() : null,
                                        ),
                                      );
                                  }}
                                />
                              </label>
                            )}
                            {existing && (
                              <div className="mt-2 flex gap-4">
                                <button
                                  className="nav-link"
                                  onClick={() => void perform(() => save(existing.value, !existing.enabled))}
                                >
                                  {existing.enabled ? t.disable : t.enable}
                                </button>
                                <button
                                  className="nav-link"
                                  onClick={() =>
                                    void perform(async () => {
                                      if (!window.confirm(t.clear)) return;
                                      await request(
                                        `memories/${existing.id}?version=${existing.version}`,
                                        "DELETE",
                                      );
                                      await switchView("memory");
                                    })
                                  }
                                >
                                  {t.remove}
                                </button>
                              </div>
                            )}
                          </div>
                        );
                      })}
                </>
              )}
              {view === "chat" && (
                <>
                  {!messages.length && !pending && (
                    <section className="mt-7">
                      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-cedar-primary/10 text-cedar-primary">
                        <Compass size={26} />
                      </div>
                      <h2 className="text-xl font-semibold tracking-tight">{t.title}</h2>
                      <p className="mb-6 mt-2 text-cedar-muted">{t.sub}</p>
                      {[
                        ...(selection && attach ? [t.current] : []),
                        ...(caps?.suggestions.map((s) => s.title) ?? []),
                      ]
                        .slice(0, 3)
                        .map((q) => (
                          <button className="nav-card" key={q} onClick={() => void send(q)}>
                            <ArrowRight className="float-right mt-1 text-cedar-muted" size={15} />
                            {q}
                          </button>
                        ))}
                    </section>
                  )}
                  {thread && messages[0]?.sequence > 1 && (
                    <button
                      className="nav-link"
                      onClick={() =>
                        void perform(async () => {
                          const earlier = await request<Message[]>(
                            `conversations/${thread.id}/messages?before=${messages[0].sequence}`,
                          );
                          setMessages([...earlier, ...messages]);
                        })
                      }
                    >
                      {t.older}
                    </button>
                  )}
                  {messages.map((message) =>
                    message.role === "user" ? (
                      <article
                        className="mb-5 ml-auto w-fit max-w-[90%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-cedar-primary/10 px-4 py-3"
                        key={message.id}
                      >
                        {message.text}
                      </article>
                    ) : (
                      <article key={message.id} className="mb-6">
                        <div className="whitespace-pre-wrap">{message.text}</div>
                        {thread &&
                          message.evidence.operation &&
                          (message.evidence.action_id || message === messages.at(-1)) && (
                            <WriteCard
                              key={message.id + String(message === messages.at(-1))}
                              tool={message.evidence.operation}
                              workspaceName={workspaceName}
                              workspace={workspace}
                              cid={thread.id}
                              id={message.evidence.action_id}
                              locale={locale}
                              versionId={attach ? versionId : null}
                              busy={busy}
                              next={message === messages.at(-1) ? message.evidence.remaining[0] : undefined}
                              proceed={(op) => void send(operationTitle(op, locale))}
                              preview={(params) =>
                                send(operationTitle(params.tool, locale), { draft: params })
                              }
                              open={(action) => void perform(() => follow(message, action))}
                            />
                          )}
                        {message.evidence.memory_action && (
                          <button
                            className="nav-link"
                            onClick={() => void perform(() => reviewNote(message))}
                          >
                            {message.evidence.memory_action === "propose_memory" ? t.save : t.memory}
                          </button>
                        )}
                        {message.evidence.generated && <small>Gemini</small>}
                        {message.evidence.compacted && (
                          <p className="mt-2 text-xs text-cedar-muted">
                            {locale === "zh-CN"
                              ? "已整理早期对话，原文仍可查阅。"
                              : "Earlier turns summarized. Original messages remain available."}
                          </p>
                        )}
                        {message.evidence.resources.map((item, i) => (
                          <button
                            className="nav-card"
                            key={item.id}
                            onClick={() => void perform(() => follow(message, resourceAction(item)))}
                          >
                            <ArrowRight className="float-right text-cedar-primary" size={16} />
                            <strong>
                              {i + 1}. {item.label}
                            </strong>
                            <p className="text-xs text-cedar-muted">
                              {item.detail} · {item.id.slice(0, 8)}
                            </p>
                          </button>
                        ))}
                        {message.evidence.features.map((feature) => (
                          <button
                            key={feature.id}
                            className="nav-card"
                            title={feature.source}
                            onClick={() =>
                              void perform(() =>
                                follow(message, { kind: "feature", destination: feature.destination }),
                              )
                            }
                          >
                            <ArrowRight size={16} className="float-right text-cedar-primary" />
                            <strong className="text-cedar-primary">{feature.title}</strong>
                            {!message.evidence.concise && <p className="mt-1 text-[13px]">{feature.guide}</p>}
                          </button>
                        ))}
                        {message.evidence.evaluations.map((ref, index) => (
                          <div className="nav-card" key={ref.task_id + ref.attempt_id}>
                            <strong>
                              {message.evidence.ordered && index + 1 + ". "}
                              {ref.model || ref.task_id.slice(0, 8)}
                            </strong>
                            <p className="text-xs text-cedar-muted">
                              {ref.task_id.slice(0, 8)} · #{ref.attempt_number ?? "—"} · {ref.status}
                            </p>
                            <p className="text-xs text-cedar-muted">
                              {new Date(ref.observed_at).toLocaleString(locale)}
                            </p>
                            {message.evidence.pending && (
                              <button
                                className="nav-link"
                                disabled={busy}
                                onClick={() =>
                                  void send(t.select, { choice: message.id, position: index + 1 })
                                }
                              >
                                {t.select}
                              </button>
                            )}
                            <div className="mt-2 flex flex-wrap gap-4">
                              {ref.attempt_id && (
                                <button
                                  className="nav-link"
                                  onClick={() =>
                                    void perform(() =>
                                      follow(message, {
                                        kind: "snapshot",
                                        destination: "evaluations",
                                        task: ref.task_id,
                                        attempt: ref.attempt_id!,
                                      }),
                                    )
                                  }
                                >
                                  {t.snapshot}
                                </button>
                              )}
                              {ref.attempt_id && (
                                <button
                                  className="nav-link"
                                  onClick={() =>
                                    ref.attempt_id &&
                                    void perform(() =>
                                      follow(message, {
                                        kind: "report",
                                        destination: "evaluations",
                                        task: ref.task_id,
                                        attempt: ref.attempt_id!,
                                      }),
                                    )
                                  }
                                >
                                  {t.report}
                                </button>
                              )}
                              {ref.dataset_version_id && (
                                <button
                                  className="nav-link"
                                  onClick={() =>
                                    void perform(() =>
                                      follow(message, {
                                        kind: "version",
                                        destination: "datasets",
                                        version: ref.dataset_version_id!,
                                      }),
                                    )
                                  }
                                >
                                  {t.dataset} v{ref.dataset_version}
                                </button>
                              )}
                            </div>
                          </div>
                        ))}
                        <div className="mt-1 flex items-center text-xs text-cedar-muted">
                          {message.evidence.more && (
                            <button
                              className="nav-link mr-2"
                              disabled={busy}
                              onClick={() => void send(t.more, { choice: message.id, next_page: true })}
                            >
                              {t.more}
                            </button>
                          )}
                          {message.evidence.memory_ids.length > 0 && <span className="mr-2">{t.used}</span>}
                          {rated === message.id ? (
                            t.feedback
                          ) : (
                            <>
                              <button
                                className="nav-icon"
                                aria-label={t.yes}
                                onClick={() => void perform(() => rate(message, "helpful"))}
                              >
                                <ThumbsUp size={13} />
                              </button>
                              <button
                                className="nav-icon"
                                aria-label={t.no}
                                onClick={() => void perform(() => rate(message, "unhelpful"))}
                              >
                                <ThumbsDown size={13} />
                              </button>
                              <button
                                className="nav-link"
                                onClick={() => void perform(() => rate(message, "wrong_target"))}
                              >
                                {locale === "zh-CN" ? "位置错误" : "Wrong destination"}
                              </button>
                            </>
                          )}
                        </div>
                      </article>
                    ),
                  )}
                  {pending && (
                    <p role="status" className="break-words">
                      {pending.text}
                      <br />
                      {progress || t.loading}
                    </p>
                  )}
                  <div ref={end} />
                </>
              )}
            </div>
            {error && (
              <p role="alert" className="px-5 py-2 text-sm text-red-700">
                {error}
              </p>
            )}
            {view === "chat" && (
              <footer>
                {caps?.operations.length ? (
                  <div className="flex flex-wrap gap-3 mb-2">
                    {caps.operations.map((op) => (
                      <button
                        key={op}
                        className="nav-link"
                        disabled={busy}
                        onClick={() => void send(operationTitle(op, locale))}
                      >
                        + {operationTitle(op, locale)}
                      </button>
                    ))}
                  </div>
                ) : null}
                {retry && (
                  <button className="nav-link" onClick={() => void send(retry.text, { retry_of: retry.id })}>
                    {t.retry}
                  </button>
                )}
                {caps?.model_enabled && (
                  <label className="mb-2 flex items-start gap-2 text-xs">
                    <input type="checkbox" checked={consent} onChange={() => setConsent(!consent)} />
                    {t.model}
                  </label>
                )}
                {versionId && (
                  <label className="flex items-center gap-2 text-xs text-cedar-muted">
                    <input type="checkbox" checked={attach} onChange={() => setAttach(!attach)} />
                    {locale === "zh-CN" ? "关联冻结版本" : "Include frozen version"} · {versionId.slice(0, 8)}
                  </label>
                )}
                {selection && (
                  <label className="mb-2 flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={attach} onChange={() => setAttach(!attach)} />
                    {t.attach} · {selection.task_id.slice(0, 8)}
                  </label>
                )}
                <form
                  className="rounded-2xl border border-cedar-border p-3 shadow-sm focus-within:border-cedar-primary"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void send(draft);
                  }}
                >
                  <textarea
                    className="w-full resize-none text-sm focus-visible:!outline-none"
                    rows={3}
                    ref={input}
                    value={draft}
                    disabled={busy}
                    placeholder={t.input}
                    aria-label={t.input}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                        event.preventDefault();
                        void send(draft);
                      }
                    }}
                  />
                  <div className="flex items-center gap-2 text-xs text-cedar-muted">
                    <span className="mr-auto">{consent && caps?.model_enabled ? "Gemini" : t.local}</span>
                    <label className="flex items-center gap-1">
                      <input type="checkbox" checked={ignore} onChange={() => setIgnore(!ignore)} />
                      {t.ignore}
                    </label>
                    {pending ? (
                      <button
                        type="button"
                        className="nav-icon"
                        aria-label={t.stop}
                        onClick={() =>
                          void perform(async () => {
                            await request(pending.path + "/cancel", "POST");
                          })
                        }
                      >
                        <Square size={17} />
                      </button>
                    ) : (
                      <button
                        className="rounded-xl bg-cedar-primary p-2 text-white"
                        disabled={!caps || !draft.trim() || busy}
                        aria-label={t.send}
                      >
                        <ArrowUp size={18} />
                      </button>
                    )}
                  </div>
                </form>
              </footer>
            )}
          </aside>
        </>
      )}
    </>
  );
}
