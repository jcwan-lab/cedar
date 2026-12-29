import { useCallback, useEffect, useState } from "react";
import { Button } from "@heroui/react";
import { ArrowLeft } from "lucide-react";
import { fetchAuthSession, fetchHealth, loginWithPassword, logoutSession, switchWorkspace } from "../core/api/access";
import { onUnauthorized } from "../core/api/client";
import { ACCESS_ERROR_CODES, CONNECTION_STATES, LOCALES, type ConnectionState, type Locale } from "../core/enums";
import { messages } from "../core/i18n/messages";
import type { AuthSessionResponse } from "../core/types/access";
import { GrantsPage } from "../features/auth/GrantsPage";
import { ConsentPage } from "../features/auth/ConsentPage";
import { LoginPage } from "../features/auth/LoginPage";
import { WorkspaceShell } from "../features/auth/WorkspaceShell";
import { CliPage } from "../features/cli/CliPage";

const LOCALE_STORAGE_KEY = "cedar.locale";

function invalidateOtherNavigators() {
  if (typeof BroadcastChannel === "undefined") return;
  const channel = new BroadcastChannel("cedar.session");
  channel.postMessage("invalidate");
  channel.close();
}

function readInitialLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return saved === LOCALES.ZH_CN ? LOCALES.ZH_CN : LOCALES.EN;
  } catch {
    return LOCALES.EN;
  }
}

function normalizePath(path: string): string {
  const clean = path.split("?")[0].replace(/\/+$/, "");
  return clean || "/";
}

export function App() {
  const [locale, setLocale] = useState<Locale>(readInitialLocale);
  const [search, setSearch] = useState(window.location.search);
  const [pathname, setPathname] = useState<string>(() => normalizePath(window.location.pathname));
  const [apiStatus, setApiStatus] = useState<ConnectionState>(CONNECTION_STATES.CHECKING);
  const [session, setSession] = useState<AuthSessionResponse | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const text = messages[locale];
  const isZh = locale === "zh-CN";

  const navigate = useCallback((nextPath: string, replace = false) => {
    const [rawPath, rawSearch] = nextPath.split("?");
    const normalized = normalizePath(rawPath);
    const fullTarget = rawSearch ? `${normalized}?${rawSearch}` : normalized;
    const currentFull = `${normalizePath(window.location.pathname)}${window.location.search}`;
    if (currentFull !== fullTarget) {
      if (replace) {
        window.history.replaceState({}, "", fullTarget);
      } else {
        window.history.pushState({}, "", fullTarget);
      }
    }
    setSearch(window.location.search);
    setPathname(normalized);
  }, []);

  useEffect(() => {
    const handlePopState = () => {
      if (!window.dispatchEvent(new Event("cedar:before-navigate", { cancelable: true }))) {
        window.history.pushState({}, "", pathname + search);
        return;
      }
      setSearch(window.location.search);
      setPathname(normalizePath(window.location.pathname));
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [pathname, search]);

  useEffect(() => {
    return onUnauthorized(() => {
      setSession(prev => {
        if (!prev) return null;
        setLoginError(messages[locale].sessionExpired);
        return null;
      });
    });
  }, [locale]);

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
    invalidateOtherNavigators();
    setSession(res.data);
  }

  async function handleSwitchWorkspace(workspaceId: string) {
    const res = await switchWorkspace(workspaceId);
    if (res.ok) {
      invalidateOtherNavigators();
      setSession(res.data);
    }
  }

  async function handleLogout() {
    await logoutSession();
    invalidateOtherNavigators();
    setSession(null);
    setLoginError(null);
    navigate("/", true);
  }

  const isPublicCliRoute = pathname === "/cli";

  // Allow unauthenticated visitors on /cli to view docs & download cedar-cli.pyz immediately
  if (!session && isPublicCliRoute) {
    return (
      <div className="min-h-screen bg-cedar-bg">
        <header className="sticky top-0 z-20 border-b border-cedar-border bg-white/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-6 py-3.5">
            <div className="flex items-center gap-3">
              <img src="/favicon.svg" alt="CEDAR" className="h-7 w-7" />
              <span className="text-base font-bold tracking-[0.14em] text-cedar-ink">CEDAR</span>
            </div>
            <div className="flex items-center gap-3">
              <div className="flex items-center rounded-xl border border-cedar-border bg-white p-0.5">
                <button
                  type="button"
                  onClick={() => handleLocaleChange("en")}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
                    locale === "en" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
                  }`}
                >
                  EN
                </button>
                <button
                  type="button"
                  onClick={() => handleLocaleChange("zh-CN")}
                  className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
                    locale === "zh-CN" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
                  }`}
                >
                  中文
                </button>
              </div>
              <Button size="sm" variant="secondary" onPress={() => navigate("/")}>
                <ArrowLeft className="h-3.5 w-3.5" />
                {isZh ? "返回登录" : "Back to Sign In"}
              </Button>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-6 py-8">
          <CliPage locale={locale} />
        </main>
      </div>
    );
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

  const grants = pathname === "/oauth/grants";
  const consent = /^\/oauth\/consent\/[a-f0-9-]{36}$/i.test(pathname);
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
        onOpenCli={consent || grants ? undefined : () => navigate("/cli")}
      />
    );
  }

  if (grants) {
    return <GrantsPage user={session.user} locale={locale} onLocaleChange={handleLocaleChange} />;
  }

  if (consent) {
    return <ConsentPage key={pathname} path={pathname} locale={locale} onLocaleChange={handleLocaleChange} />;
  }

  return (
    <WorkspaceShell
      session={session}
      locale={locale}
      apiStatus={apiStatus}
      text={text}
      search={search}
      pathname={pathname}
      onNavigate={navigate}
      onLocaleChange={handleLocaleChange}
      onSwitchWorkspace={handleSwitchWorkspace}
      onLogout={handleLogout}
      onRefreshSession={() => void refreshSession()}
    />
  );
}
