import { useEffect, useState } from "react";
import { fetchAuthSession, fetchHealth, loginWithPassword, logoutSession, switchWorkspace } from "../core/api/access";
import { ACCESS_ERROR_CODES, CONNECTION_STATES, LOCALES, type ConnectionState, type Locale } from "../core/enums";
import { messages } from "../core/i18n/messages";
import type { AuthSessionResponse } from "../core/types/access";
import { LoginPage } from "../features/auth/LoginPage";
import { WorkspaceShell } from "../features/auth/WorkspaceShell";

const LOCALE_STORAGE_KEY = "cedar.locale";

function readInitialLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return saved === LOCALES.ZH_CN ? LOCALES.ZH_CN : LOCALES.EN;
  } catch {
    return LOCALES.EN;
  }
}

export function App() {
  const [locale, setLocale] = useState<Locale>(readInitialLocale);
  const [apiStatus, setApiStatus] = useState<ConnectionState>(CONNECTION_STATES.CHECKING);
  const [session, setSession] = useState<AuthSessionResponse | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const text = messages[locale];

  function handleLocaleChange(next: Locale) {
    setLocale(next);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
    } catch {
      // ignore storage quota errors
    }
  }

  async function refreshSession() {
    const res = await fetchAuthSession();
    setSession(res.ok ? res.data : null);
    setSessionLoading(false);
  }

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  useEffect(() => {
    let active = true;
    fetchHealth().then(res => {
      if (active) setApiStatus(res.ok ? CONNECTION_STATES.ONLINE : CONNECTION_STATES.OFFLINE);
    });
    fetchAuthSession().then(res => {
      if (!active) return;
      setSession(res.ok ? res.data : null);
      setSessionLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogin(username: string, password: string) {
    setSubmitting(true);
    setLoginError(null);
    const res = await loginWithPassword(username, password);
    setSubmitting(false);
    if (!res.ok) {
      setLoginError(res.error?.code === ACCESS_ERROR_CODES.RATE_LIMITED ? text.rateLimited : text.loginFailed);
      return;
    }
    setSession(res.data);
  }

  async function handleSwitchWorkspace(workspaceId: string) {
    const res = await switchWorkspace(workspaceId);
    if (res.ok) setSession(res.data);
  }

  async function handleLogout() {
    await logoutSession();
    setSession(null);
  }

  if (sessionLoading) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-cedar-bg">
        <div className="flex items-center gap-3 text-sm font-medium text-cedar-muted">
          <img src="/favicon.svg" alt="CEDAR" className="h-7 w-7 animate-pulse" />
          <span>{text.checking}</span>
        </div>
      </div>
    );
  }

  if (!session) {
    return (
      <LoginPage
        text={text}
        locale={locale}
        apiStatus={apiStatus}
        error={loginError}
        submitting={submitting}
        onLocaleChange={handleLocaleChange}
        onSubmit={handleLogin}
      />
    );
  }

  return (
    <WorkspaceShell
      session={session}
      locale={locale}
      apiStatus={apiStatus}
      text={text}
      onLocaleChange={handleLocaleChange}
      onSwitchWorkspace={handleSwitchWorkspace}
      onLogout={handleLogout}
      onRefreshSession={() => void refreshSession()}
    />
  );
}
