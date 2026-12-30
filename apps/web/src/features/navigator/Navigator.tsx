import { CedarSelect } from "../../components/CedarSelect";
import { MemorySettings, MemorySuggestion } from "./MemorySettings";
import { useCurrentLinks } from "./PageState";
import { usePageActions } from "./usePageActions";
import { usePanelSize } from "./PanelSize";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronsLeft,
  ChevronsRight,
  RotateCcw,
  ArrowRight,
  ArrowUp,
  ArrowDown,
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
import { streamNavigator } from "../../core/api/navigatorStream";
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
import { Activity, Answer, CopyAnswer, StopButton, UserMessage } from "./ChatContent";
import "./Navigator.css";
import { ReportDownloads } from "./ReportDownloads";
import { ExportCard } from "./ExportCard";

interface PendingTurn {
  id: string;
  text: string;
  path?: string;
  controller?: AbortController;
}

interface Props {
  workspace: string;
  workspaceName: string;
  pageName: string;
  locale: Locale;
  userId: string;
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
  userId,
  page,
  selection,
  versionId,
  navigate,
}: Props) {
  const t = navigatorText[locale];
  const request = useMemo(() => navigatorClient(workspace), [workspace]);
  const links = useCurrentLinks();
  const { openTimeline, drawerOpen, closeTimeline } = useAsyncJobs();
  const [job, setJob] = useState<string | null | undefined>();
  const zh = locale === "zh-CN";
  const size = usePanelSize(userId, zh);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"chat" | "history" | "memory">("chat");
  const [caps, setCaps] = useState<Capabilities>();
  const [paused, setPaused] = useState(false);
  const canChat = Boolean(caps?.model_enabled && !paused);
  const [thread, setThread] = useState<Conversation>();
  const [threads, setThreads] = useState<Conversation[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryReceipt, setMemoryReceipt] = useState<{ id: string; saved: boolean }>();
  const [draft, setDraft] = useState("");
  const [ignore, setIgnore] = useState(false);
  const [attach, setAttach] = useState(true);
  const [pending, setPending] = useState<PendingTurn>();
  const [stopping, setStopping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [progress, setProgress] = useState("");
  const [preview, setPreview] = useState<{ text: string; language: Locale }>();
  const [retry, setRetry] = useState<{ id: string; text: string }>();
  const [historyMore, setHistoryMore] = useState(false);
  const [offset, setOffset] = useState(0);
  const [rated, setRated] = useState<string>();
  const input = useRef<HTMLTextAreaElement>(null);
  const followTail = useRef(true);
  const [showLatest, setShowLatest] = useState(false);
  const lastMessage = messages.at(-1);
  const submitted = pending && messages.some((item) => item.request_id === pending.id);
  const waiting = pending && !(lastMessage?.request_id === pending.id && lastMessage.role === "assistant");
  const trigger = useRef<HTMLButtonElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const reading = useRef<{ thread: string; last: string; top: number } | null>(null);
  const alive = useRef(true);
  const sending = useRef(false);

  const {
    snapshot,
    layer,
    actions: offered,
    moreActions: extraOffers,
    refreshActions,
  } = usePageActions(request, open, page, locale, attach, selection, versionId, job);
  const localActions =
    snapshot?.focus &&
    (["template_designer", "annotation", "dag"].includes(snapshot.focus.view) ||
      (snapshot.focus.view === "template" && snapshot.focus.template_tab === "validate"))
      ? links.slice(0, 3)
      : [];
  const actions = offered.slice(0, 3 - localActions.length);
  const moreActions = [...offered.slice(actions.length).filter((a) => a.kind === "prepare"), ...extraOffers];
  function show() {
    if (drawerOpen) {
      setJob(layer?.focus.view === "job" ? layer.focus.object_id : null);
      closeTimeline();
    } else setJob(undefined);
    setOpen(true);
  }
  function close() {
    const viewport = transcript.current;
    const last = messages.at(-1)?.id;
    reading.current =
      view === "chat" &&
      thread &&
      last &&
      viewport &&
      viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop >= 8
        ? { thread: thread.id, last, top: viewport.scrollTop }
        : null;
    setOpen(false);
    requestAnimationFrame(() => trigger.current?.focus());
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
      if (
        event.defaultPrevented ||
        document.querySelector('[role="dialog"][aria-modal="true"]:not([hidden]),dialog[open]')
      )
        return;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (open) close();
        else show();
      }
      if (open && event.key === "Escape" && !size.cancel()) close();
    };
    window.addEventListener("keydown", key);
    return () => {
      alive.current = false;
      window.removeEventListener("keydown", key);
    };
  }, [open, drawerOpen, layer, view, thread?.id, messages.at(-1)?.id]);

  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    void import("./MarkdownText");
    setCaps(undefined);
    setPaused(false);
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
    setJob(undefined);
  }, [page]);
  useEffect(() => {
    setAttach(true);
  }, [selection?.task_id, selection?.attempt_id, versionId, page, job]);
  useEffect(() => {
    const viewport = transcript.current;
    if (!open || view !== "chat" || !viewport) return;
    const saved = reading.current;
    reading.current = null;
    if (saved && saved.thread === thread?.id && saved.last === lastMessage?.id && !pending) {
      viewport.scrollTop = saved.top;
      return;
    }
    if (!pending && !draft) input.current?.focus({ preventScroll: true });
    if (pending && !submitted) followTail.current = true;
    if (!followTail.current) return;
    const answer = viewport.querySelector<HTMLElement>(".nav-answer:last-child");
    // Keep the beginning of a long answer in view, not just its last line.
    viewport.scrollTop = answer
      ? viewport.scrollTop + answer.getBoundingClientRect().top - viewport.getBoundingClientRect().top - 16
      : viewport.scrollHeight;
  }, [open, view, lastMessage?.id, pending?.id]);

  useEffect(() => {
    const viewport = transcript.current;
    if (!open || view !== "chat" || !viewport) return;
    const track = () => {
      const remaining = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight;
      followTail.current = remaining < 12;
      setShowLatest(remaining > 48);
    };
    track();
    const observer = new ResizeObserver(() => {
      if (followTail.current) viewport.scrollTop = viewport.scrollHeight;
      track();
    });
    observer.observe(viewport);
    viewport.addEventListener("toggle", track, true);
    viewport.addEventListener("scroll", track);
    return () => {
      observer.disconnect();
      viewport.removeEventListener("toggle", track, true);
      viewport.removeEventListener("scroll", track);
    };
  }, [open, view]);

  useEffect(() => {
    const viewport = transcript.current;
    if (!preview || !open || view !== "chat" || !viewport) return;
    if (followTail.current) viewport.scrollTop = viewport.scrollHeight;
    setShowLatest(viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight > 48);
  }, [preview, open, view]);

  async function stopTurn() {
    if (!pending?.path || stopping) return;
    setStopping(true);
    try {
      const run = await request<Run>(pending.path + "/cancel", "POST");
      // Abort the long POST only after the server has recorded the cancellation.
      if (run.state === "cancelled") {
        setPreview(undefined);
        pending.controller?.abort();
      }
    } catch {
      if (alive.current) setError(t.error);
    } finally {
      setStopping(false);
    }
  }

  async function load(id: string) {
    const path = "conversations/" + id;
    const [current, items] = await Promise.all([
      request<Conversation>(path),
      request<Message[]>(path + "/messages"),
    ]);
    if (!alive.current) return;
    setThread(current);
    setMessages(items);
    setRetry(undefined);
    if (current.active_request && !sending.current) {
      const path = "conversations/" + id + "/requests/" + current.active_request;
      const text = items.find((item) => item.request_id === current.active_request)?.text ?? "";
      setProgress("");
      setPending({ path, text, id: current.active_request });
      setBusy(true);
      setView("chat");
      try {
        let state = await request<Run>(path);
        while (alive.current && ["pending", "running"].includes(state.state)) {
          setProgress(state.stage);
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
    if (!sending.current) setDraft("");
  }

  async function send(
    value: string,
    extra?: {
      quick?: { key: string; revision: string };
      draft?: Draft;
      choice?: string;
      position?: number;
      next_page?: boolean;
      retry_of?: string;
    },
  ) {
    const text = value.trim();
    if (!text || busy || sending.current || !caps) return;
    const chat = !extra?.quick && !extra?.draft && !extra?.choice;
    if (chat && !canChat) {
      setError(t.unavailable);
      return;
    }
    if (Array.from(text).length > 4000) {
      setError(
        locale === "zh-CN"
          ? "单条消息最多 4,000 个字符，请分段发送。"
          : "Split your message into parts of up to 4,000 characters.",
      );
      return;
    }
    const externalConsent = chat && Boolean(caps.requires_external_consent);
    if (externalConsent && !window.confirm(
      locale === "zh-CN"
        ? "本次将向 Gemini 发送经筛查的消息、近期问题、相关摘要、偏好和页面及工具信息。筛查无法识别所有敏感内容。确认发送？"
        : "Send screened messages, recent questions, relevant summaries, preferences, page and tool context to Gemini for this turn? Screening may miss sensitive data.",
    )) return;
    sending.current = true;
    setRetry(undefined);
    setProgress("");
    setBusy(true);
    setError("");
    const request_id = crypto.randomUUID();
    setPending({ id: request_id, text });
    if (chat) setDraft("");
    try {
      const current = thread ?? (await request<Conversation>("conversations", "POST"));
      if (!alive.current) return;
      setThread(current);
      const path = "conversations/" + current.id;
      const status = path + "/requests/" + request_id;
      const controller = new AbortController();
      setPending({ id: request_id, path: status, text, controller });
      const body = {
        request_id,
        text,
        version: current.version,
        language: locale,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        page: snapshot,
        ignore_memory: ignore || !caps.memory_enabled,
        allow_model: chat && caps.model_enabled,
        ...(externalConsent ? { external_consent: true } : {}),
        ...extra,
      };
      setIgnore(false);
      let run: Run;
      try {
        if (chat) {
          run = await streamNavigator(workspace, current.id, body, controller.signal, (event) => {
            if (!alive.current || controller.signal.aborted) return;
            if (event.type === "stage") setProgress(event.stage);
            else setPreview((old) => ({ text: (old?.text ?? "") + event.text, language: event.language }));
          });
          if (run.state !== "completed" || run.fallback || !run.answer) setPreview(undefined);
          else setPreview({ text: run.answer.text, language: run.answer.language ?? locale });
        } else {
          run = await request<Run>(path + "/messages", "POST", body, controller.signal);
        }
      } catch (err) {
        setPreview(undefined);
        if (!alive.current) return;
        if (err instanceof NavigatorError && err.status < 500) throw err;
        run = await request<Run>(status);
      }
      while (alive.current && (run.state === "pending" || run.state === "running")) {
        setProgress(run.stage);
        await new Promise((resolve) => setTimeout(resolve, 800));
        run = await request<Run>(status);
      }
      if (!alive.current) return;
      await load(current.id);
      if (chat && run.fallback && run.state === "completed") {
        setDraft((value) => value || text);
        if (
          [
            "provider",
            "model_unavailable",
            "daily_limit",
            "rate_limited",
            "model_disabled",
            "timeout",
          ].includes(run.fallback)
        ) {
          setPaused(true);
        }
      }
      if (run.state !== "completed") {
        if (chat) {
          setRetry({ id: request_id, text });
          setDraft((value) => value || text);
        }
        if (run.state !== "cancelled") setError(t.error);
      }
    } catch (err) {
      if (extra?.quick && err instanceof NavigatorError && [404, 409, 422].includes(err.status)) {
        refreshActions();
        setError(
          locale === "zh-CN"
            ? "当前操作已失效，请刷新页面后重试。"
            : "This action is no longer available. Refresh and try again.",
        );
      } else if (
        !extra &&
        snapshot?.focus &&
        ["runners", "models"].includes(snapshot.focus.view) &&
        err instanceof NavigatorError &&
        err.status === 404
      ) {
        refreshActions();
        setDraft((value) => value || text);
        setError(
          zh
            ? "当前列表无法核实，请刷新页面或检查访问权限。"
            : "Unable to verify this list. Refresh or check access.",
        );
      } else if (extra?.draft && err instanceof NavigatorError && [400, 422].includes(err.status)) {
        setError(
          locale === "zh-CN"
            ? "本步参数未通过校验，请修改后重新预览。已完成的操作保持不变。"
            : "Check this step’s fields and preview again. Completed actions are unchanged.",
        );
      } else {
        if (chat) setDraft((value) => value || text);
        fail(err);
      }
    } finally {
      sending.current = false;
      setPreview(undefined);
      setBusy(false);
      setPending(undefined);
    }
  }

  async function switchView(next: typeof view) {
    setError("");
    if (next === "history") {
      const items = await request<Conversation[]>("conversations");
      setThreads(items);
      setOffset(items.length);
      setHistoryMore(items.length === 30);
    }
    if (next === "memory") {
      setMemoryReceipt(undefined);
      setMemories(await request<Memory[]>("memories"));
    }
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
    setRetry(undefined);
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
        onClick={show}
        className="cedar-nav-trigger"
      >
        <Compass size={23} />
      </button>
      {open && (
        <>
          <div aria-hidden="true" className="cedar-nav-space" style={{ width: size.width }} />
          <button aria-label={t.close} className="fixed inset-0 z-50 bg-black/20 md:hidden" onClick={close} />
          <aside
            className="cedar-nav"
            data-short={size.height <= 480 || undefined}
            aria-label="CEDAR Navigator"
            style={{ width: size.width, height: size.height, bottom: size.bottom }}
          >
            {size.handle("width")}
            {size.handle("height")}
            <header className="flex items-center gap-1 border-b border-cedar-border px-4 py-3">
              <Compass className="mr-1 text-cedar-primary" size={20} />
              <strong className="mr-auto text-base">Navigator</strong>
              {size.canResizeWidth && (
                <button
                  type="button"
                  className="nav-icon"
                  title={size.wide ? (zh ? "还原宽度" : "Restore width") : zh ? "向左展开" : "Expand left"}
                  onClick={size.toggleWidth}
                >
                  {size.wide ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
                </button>
              )}
              <button className="nav-icon" title={zh ? "重置尺寸" : "Reset size"} onClick={size.reset}>
                <RotateCcw size={15} />
              </button>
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
              {job !== undefined ? (
                <button
                  className="nav-link"
                  onClick={() => {
                    close();
                    openTimeline(job);
                  }}
                >
                  {zh ? "返回作业" : "Back to jobs"}
                </button>
              ) : (
                pageName && (
                  <>
                    <span aria-hidden="true">/</span>
                    <span className="shrink-0">{pageName}</span>
                    {layer?.title && (
                      <span className="truncate" title={layer.title}>
                        {layer.title}
                      </span>
                    )}
                    {layer?.focus.view === "models" && <span>{zh ? "模型" : "Models"}</span>}
                    {layer?.focus.view === "project" && (
                      <span className="shrink-0">
                        {zh
                          ? {
                              overview: "总览",
                              details: "任务与数据",
                              metrics: "指标",
                              members: "成员",
                              export: "导出",
                            }[layer.focus.tab]
                          : layer.focus.tab}
                      </span>
                    )}
                  </>
                )
              )}
            </div>
            <div ref={transcript} className="nav-transcript min-h-0 flex-1 overflow-y-auto p-5">
              {view !== "chat" && (
                <button
                  className="nav-link mb-3"
                  onClick={() => {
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
              {view === "memory" && caps && (
                <MemorySettings
                  locale={locale}
                  caps={caps}
                  items={memories}
                  workspaceName={workspaceName}
                  request={request}
                  setEnabled={(enabled) => {
                    setIgnore(false);
                    setCaps((prev) => prev && { ...prev, memory_enabled: enabled });
                  }}
                  refresh={async () => setMemories(await request<Memory[]>("memories"))}
                  fail={fail}
                />
              )}
              {view === "chat" && (
                <>
                  {!messages.length && !pending && (
                    <section className="mt-7">
                      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-cedar-primary/10 text-cedar-primary">
                        <Compass size={26} />
                      </div>
                      <h2 className="text-xl font-semibold tracking-tight">{t.title}</h2>
                      <p className="mb-6 mt-2 text-cedar-muted">{canChat ? t.sub : t.shortcuts}</p>
                      {canChat &&
                        [
                          ...(selection && attach ? [t.current] : []),
                          ...(links.length
                            ? []
                            : (caps?.suggestions
                                .filter((s) => !actions.some((a) => a.key === s.id))
                                .map((s) => s.title) ?? [])),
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
                      <UserMessage key={message.request_id} text={message.text} />
                    ) : (
                      <article key={message.id} className="nav-answer">
                        <Answer text={message.text} language={message.language} />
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
                              versionId={message.evidence.page?.version_id ?? null}
                              targetId={
                                ["publish_template", "update_template_version"].includes(
                                  message.evidence.operation,
                                ) && message.evidence.page?.focus?.view === "template"
                                  ? message.evidence.page.focus.template_version_id
                                  : [
                                        "freeze_dataset",
                                        "update_dataset",
                                        "derive_dataset_draft",
                                        "save_item_draft",
                                        "review_dataset_draft",
                                      ].includes(message.evidence.operation) &&
                                      message.evidence.page?.focus?.view === "dataset"
                                    ? message.evidence.page.focus.object_id
                                    : ["publish_runner", "update_runner_version"].includes(
                                          message.evidence.operation,
                                        ) && message.evidence.page?.focus?.view === "dag"
                                      ? message.evidence.page.focus.runner_version_id
                                      : [
                                            "submit_review",
                                            "submit_annotation",
                                            "save_attempt_draft",
                                            "skip_attempt",
                                          ].includes(message.evidence.operation) &&
                                          message.evidence.page?.focus?.view === "annotation"
                                        ? message.evidence.page.focus.object_id
                                        : [
                                              "trigger_evaluation",
                                              "rerun_evaluation",
                                              "retry_node",
                                              "cancel_evaluation",
                                            ].includes(message.evidence.operation)
                                          ? (message.evidence.page?.attempt_id ?? undefined)
                                          : undefined
                              }
                              projectId={
                                message.evidence.page?.focus?.view === "project"
                                  ? message.evidence.page.focus.project_id
                                  : undefined
                              }
                              busy={busy}
                              next={message === messages.at(-1) ? message.evidence.remaining[0] : undefined}
                              proceed={(op) => void send(operationTitle(op, locale))}
                              preview={(params) =>
                                send(operationTitle(params.tool, locale), { draft: params })
                              }
                              open={(action) => void perform(() => follow(message, action))}
                            />
                          )}
                        {message.evidence.memory_action === "forget_memory" && (
                          <button className="nav-link" onClick={() => void perform(() => switchView("memory"))}>
                            {t.memory}
                          </button>
                        )}
                        {caps?.memory_enabled && message.evidence.memory_proposal && (
                          <MemorySuggestion
                            key={message.id}
                            locale={locale}
                            proposal={message.evidence.memory_proposal}
                            scope={caps.topics[message.evidence.memory_proposal.topic] ?? workspaceName}
                            onDecide={async (confirmed) => {
                              await request("memory-proposals/" + message.id, "POST", { confirmed });
                              setMemoryReceipt({ id: message.id, saved: confirmed });
                              setMessages((items) =>
                                items.map((item) =>
                                  item.id === message.id
                                    ? { ...item, evidence: { ...item.evidence, memory_action: null, memory_proposal: null } }
                                    : item,
                                ),
                              );
                            }}
                            fail={fail}
                          />
                        )}
                        {memoryReceipt?.id === message.id && (
                          <p className="mt-2 text-xs text-cedar-muted" role="status">
                            {memoryReceipt.saved ? t.remembered : t.discarded}
                          </p>
                        )}
                        {message.evidence.compacted && (
                          <p className="mt-2 text-xs text-cedar-muted">
                            {locale === "zh-CN"
                              ? "已整理早期对话，原文仍可查阅。"
                              : "Earlier turns summarized. Original messages remain available."}
                          </p>
                        )}
                        {message.evidence.export_panel && (
                          <ExportCard
                            workspace={workspace}
                            message={message}
                            kind={message.evidence.export_panel}
                            zh={(message.language ?? locale) === "zh-CN"}
                            latest={message === messages.at(-1)}
                          />
                        )}
                        {message.evidence.features.some(f => f.id === "evaluations.report") && (
                          <ReportDownloads workspace={workspace} zh={(message.language ?? locale) === "zh-CN"}
                            task={message.evidence.page?.task_id} attempt={message.evidence.page?.attempt_id} />
                        )}
                        {message.evidence.resources.map((item, i) => item.kind === message.evidence.export_panel ? null : (
                          <div key={item.id}>
                          <button
                            className="nav-card"
                            onClick={() =>
                              item.kind === "project" && message.evidence.pending
                                ? void send(t.select, { choice: message.id, position: i + 1 })
                                : void perform(() => follow(message, resourceAction(item)))
                            }
                          >
                            <ArrowRight className="float-right text-cedar-primary" size={16} />
                            <strong>
                              {i + 1}. {item.kind === "job" ? item.display_id ?? item.label : item.label}
                              {item.dataset_display_id && ` ${item.dataset_display_id}`}
                            </strong>
                            <p className="text-xs text-cedar-muted">
                              {item.detail}
                              {item.kind !== "job" && item.display_id && `${item.detail ? " · " : ""}${item.display_id}`}
                            </p>
                          </button>
                          {!message.evidence.pending && !message.evidence.export_panel &&
                            ((item.kind === "project" && caps?.topics["projects.export"]) ||
                             ((item.kind === "dataset" || item.kind === "version") && caps?.topics["exports.download"] && caps?.topics["datasets.home"])) && (
                            <ExportCard workspace={workspace} message={message} latest={false} resource={item}
                              kind={item.kind === "project" ? "project" : "dataset"} zh={(message.language ?? locale) === "zh-CN"} />
                          )}
                          </div>
                        ))}
                        {message.evidence.features.map((feature) => (
                          <div key={feature.id}>
                            <button
                              className={message.evidence.export_panel ? "nav-link mt-2 text-xs" : "nav-card"}
                              title={feature.source}
                              onClick={() =>
                                void perform(() =>
                                  follow(message, { kind: "feature", destination: feature.destination }),
                                )
                              }
                            >
                              <ArrowRight size={16} className="float-right text-cedar-primary" />
                              <strong className="text-cedar-primary">
                                {message.evidence.export_panel
                                  ? ((message.language ?? locale) === "zh-CN" ? "打开原页面" : "Open full page")
                                  : feature.title}
                              </strong>
                              {!message.evidence.export_panel && message.language !== "zh-CN" && !message.evidence.concise && (
                                <p className="mt-1 text-[13px]">{feature.guide}</p>
                              )}
                            </button>
                            {message.language === "zh-CN" && (
                              <details className="mt-1 text-xs text-cedar-muted">
                                <summary className="cursor-pointer">查看英文指南原文</summary>
                                <p lang="en" className="mt-1">{feature.guide}</p>
                              </details>
                            )}
                          </div>
                        ))}
                        {message.evidence.evaluations.map((ref, index) => (
                          <div className="nav-card" key={ref.task_id + ref.attempt_id}>
                            <strong>
                              {message.evidence.ordered && index + 1 + ". "}
                              {ref.model || (locale === "zh-CN" ? "评估任务" : "Evaluation")}
                            </strong>
                            <p className="text-xs text-cedar-muted">
                              {ref.display_id && `${ref.display_id} · `}
                              {locale === "zh-CN" ? "执行" : "Attempt"} #{ref.attempt_number ?? "—"} · {ref.status}
                            </p>
                            <p className="text-xs text-cedar-muted">
                              {new Date(ref.observed_at).toLocaleString(locale)}
                            </p>
                            {ref.attempt_id && (
                              <ReportDownloads workspace={workspace} zh={(message.language ?? locale) === "zh-CN"}
                                task={ref.task_id} attempt={ref.attempt_id} pinned />
                            )}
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
                        <div className="nav-response-tools">
                          <CopyAnswer text={message.text} locale={locale} />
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
                            </>
                          )}
                        </div>
                      </article>
                    ),
                  )}
                  {pending && !submitted && <UserMessage key={pending.id} text={pending.text} />}
                  {waiting && (preview && !stopping ? (
                    <article className="nav-answer" aria-busy="true" dir="auto">
                      <Answer text={preview.text} language={preview.language} />
                    </article>
                  ) : (
                    <Activity stage={progress} locale={locale} stopping={stopping} />
                  ))}
                </>
              )}
            </div>
            {view === "chat" && showLatest && (
              <div className="relative h-0 shrink-0">
                <button
                  className="nav-latest"
                  type="button"
                  title={t.latest}
                  aria-label={t.latest}
                  onClick={() => {
                    const viewport = transcript.current;
                    if (viewport) viewport.scrollTop = viewport.scrollHeight;
                  }}
                >
                  <ArrowDown size={16} />
                </button>
              </div>
            )}
            {error && (
              <p role="alert" className="px-5 py-2 text-sm text-red-700">
                {error}
              </p>
            )}
            {view === "chat" && (
              <footer>
                {snapshot && moreActions.length === 1 && moreActions[0].key.startsWith("download.") ? (
                  <button type="button" disabled={busy || !caps} className="nav-link text-xs"
                    onClick={() => void send(moreActions[0].label, {quick: { key: moreActions[0].key, revision: snapshot.revision }})}>
                    {moreActions[0].label}
                  </button>
                ) : snapshot && moreActions.length > 0 && (
                  <CedarSelect
                    ariaLabel={zh ? "本页操作" : "Page actions"}
                    className="max-w-full"
                    size="sm"
                    value=""
                    disabled={busy || !caps}
                    placeholder={zh ? "更多本页操作" : "More page actions"}
                    options={moreActions.map((a) => ({ value: a.key, label: a.label }))}
                    onChange={(value) => {
                      const action = moreActions.find((a) => a.key === value);
                      if (action)
                        void send(action.label, { quick: { key: action.key, revision: snapshot.revision } });
                    }}
                  />
                )}
                {job === undefined && !page && links.length > 0 && (
                  <div className="nav-actions">
                    {links.map((link) => (
                      <button
                        type="button"
                        className="nav-link"
                        key={link.label}
                        onClick={() => {
                          link.visit();
                          close();
                        }}
                      >
                        {link.label}
                      </button>
                    ))}
                  </div>
                )}
                {snapshot && (actions.length > 0 || localActions.length > 0) && (
                  <div className="nav-actions">
                    {localActions.map((link) => (
                      <button
                        key={link.label}
                        type="button"
                        className="nav-link"
                        disabled={busy || !caps}
                        onClick={() => {
                          link.visit();
                          close();
                        }}
                      >
                        {link.label}
                      </button>
                    ))}
                    {actions.map((action) => (
                      <button
                        key={action.key}
                        className="nav-link"
                        type="button"
                        disabled={busy || !caps}
                        onClick={() =>
                          void send(action.label, { quick: { key: action.key, revision: snapshot.revision } })
                        }
                      >
                        {action.kind === "prepare" ? "+ " : ""}
                        {action.label}
                      </button>
                    ))}
                  </div>
                )}
                {(job || (layer && !versionId && !selection)) && (
                  <label className="flex items-center gap-2 text-xs text-cedar-muted">
                    <input type="checkbox" checked={attach} onChange={() => setAttach(!attach)} />
                    {zh ? "关联当前视图" : "Include current view"}
                  </label>
                )}
                {retry && canChat && (
                  <button className="nav-link" onClick={() => void send(retry.text, { retry_of: retry.id })}>
                    {t.retry}
                  </button>
                )}
                {pending && !canChat && (
                  <StopButton locale={locale} disabled={!pending.path || stopping} stop={stopTurn} />
                )}
                {caps && (
                  <p className="nav-disclosure" role="status">
                    {canChat ? t.model : t.unavailable}
                    {paused && caps.model_enabled && (
                      <button className="nav-link ml-1" type="button" onClick={() => setPaused(false)}>
                        {t.retry}
                      </button>
                    )}
                  </p>
                )}
                {job === undefined && versionId && (
                  <label className="flex items-center gap-2 text-xs text-cedar-muted">
                    <input type="checkbox" checked={attach} onChange={() => setAttach(!attach)} />
                    {locale === "zh-CN" ? "关联冻结版本" : "Include frozen version"} · {versionId.slice(0, 8)}
                  </label>
                )}
                {job === undefined && selection && (
                  <label className="mb-2 flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={attach} onChange={() => setAttach(!attach)} />
                    {t.attach} · {selection.task_id.slice(0, 8)}
                  </label>
                )}
                {canChat && (
                  <form
                    className="nav-composer"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void send(draft);
                    }}
                  >
                    {size.handle("input")}
                    <textarea
                      style={{ height: size.input }}
                      className="w-full resize-none text-sm focus-visible:!outline-none"
                      rows={3}
                      ref={input}
                      value={draft}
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
                      <div className="mr-auto">
                        {caps?.memory_enabled && (
                          <label className="flex items-center gap-1.5">
                            <input type="checkbox" checked={ignore} onChange={() => setIgnore(!ignore)} />
                            {t.ignore}
                          </label>
                        )}
                      </div>
                      {pending ? (
                        <StopButton locale={locale} disabled={!pending.path || stopping} stop={stopTurn} />
                      ) : (
                        <button
                          className="nav-submit"
                          disabled={!caps || !draft.trim() || busy}
                          aria-label={t.send}
                        >
                          <ArrowUp size={18} />
                        </button>
                      )}
                    </div>
                  </form>
                )}
              </footer>
            )}
          </aside>
        </>
      )}
    </>
  );
}
