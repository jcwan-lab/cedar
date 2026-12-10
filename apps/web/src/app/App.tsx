import { useEffect, useState } from "react";
import {
  fetchAuthSession,
  fetchHealth,
  logoutSession,
  switchWorkspace,
} from "../core/api/access";
import { messages } from "../core/i18n/messages";
import type { AuthSessionResponse } from "../core/types/access";
import {
  CONNECTION_STATES,
  LOCALES,
  type ConnectionState,
  type Locale,
} from "../core/enums";
import { LoginView } from "../features/auth/LoginView";
import { WorkspaceShell } from "../features/auth/WorkspaceShell";
import { CliPage } from "../features/cli/CliPage";

export function App() {
  const [locale, setLocale] = useState<Locale>(() =>
    localStorage.getItem("cedar.locale") === LOCALES.ZH_CN ? LOCALES.ZH_CN : LOCALES.EN,
  );
  const [connection, setConnection] = useState<ConnectionState>(CONNECTION_STATES.CHECKING);
  const [session, setSession] = useState<AuthSessionResponse | null>(null);
  const [sessionLoaded, setSessionLoaded] = useState(false);

  const text = messages[locale];
  const isCliPage = ["/cli", "/cli/"].includes(window.location.pathname);

  useEffect(() => {
    document.documentElement.lang = locale;
    localStorage.setItem("cedar.locale", locale);
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    async function bootstrap() {
      try {
        const health = await fetchHealth(controller.signal);
        setConnection(
          health.ok && health.data.status === "ok"
            ? CONNECTION_STATES.ONLINE
            : CONNECTION_STATES.OFFLINE,
        );
      } catch {
        if (!controller.signal.aborted) setConnection(CONNECTION_STATES.OFFLINE);
      }

      try {
        const authRes = await fetchAuthSession(controller.signal);
        setSession(authRes.ok ? authRes.data : null);
      } catch {
        if (!controller.signal.aborted) setSession(null);
      } finally {
        if (!controller.signal.aborted) setSessionLoaded(true);
      }
    }
    void bootstrap();
    return () => controller.abort();
  }, []);

  async function handleSwitchWorkspace(workspaceId: string) {
    const res = await switchWorkspace(workspaceId);
    if (res.ok) setSession(res.data);
  }

  async function handleLogout() {
    await logoutSession();
    setSession(null);
  }

  return (
    <main>
      <header>
        <nav>
          <a href="/" className="brand">
            <img src="/favicon.svg" alt="" width="24" height="24" />
            <span>CEDAR</span>
          </a>
          <a href="/cli" aria-current={isCliPage ? "page" : undefined}>CLI</a>
        </nav>
        <div className="header-actions">
          <span role="status" className={connection}>{text[connection]}</span>
          {session && (
            <button type="button" className="ghost-btn" onClick={() => void handleLogout()}>
              {text.signOut}
            </button>
          )}
          <label>
            {text.language}
            <select
              value={locale}
              onChange={event =>
                setLocale(event.target.value === LOCALES.ZH_CN ? LOCALES.ZH_CN : LOCALES.EN)
              }
            >
              <option value={LOCALES.EN}>English</option>
              <option value={LOCALES.ZH_CN}>简体中文</option>
            </select>
          </label>
        </div>
      </header>

      {isCliPage ? (
        <CliPage locale={locale} />
      ) : !sessionLoaded ? null : session ? (
        <WorkspaceShell
          session={session}
          locale={locale}
          text={text}
          onSwitchWorkspace={id => void handleSwitchWorkspace(id)}
        />
      ) : (
        <LoginView text={text} onAuthenticated={setSession} />
      )}
    </main>
  );
}
