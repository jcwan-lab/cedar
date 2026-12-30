import { PageState } from "../navigator/PageState";
import { useEffect, useState, type ReactNode } from "react";
import { Button, Chip, Separator } from "@heroui/react";
import {
  Activity,
  ClipboardList,
  Clock,
  Cpu,
  Database,
  Download,
  FileCode2,
  FolderKanban,
  KeyRound,
  Loader2,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Shield,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { grantMessages } from "../../core/i18n/grants";
import { CedarSelect } from "../../components/CedarSelect";
import type { ConnectionState, Locale, ModuleKey } from "../../core/enums";
import { MODULE_KEYS } from "../../core/enums";
import type { AppMessages } from "../../core/i18n/messages";
import type { AuthSessionResponse } from "../../core/types/access";
import { PlatformAdminView } from "../acl/PlatformAdminView";
import { UserAclView } from "../acl/UserAclView";
import { CliPage } from "../cli/CliPage";
import { DatasetsView } from "../datasets/DatasetsView";
import { ExportsView } from "../datasets/ExportsView";
import { EvaluationsView } from "../evaluations/EvaluationsView";
import { RunnersView } from "../evaluations/RunnersView";
import { AsyncJobsProvider, useAsyncJobs } from "../jobs/AsyncJobsContext";
import { ProjectsManagementView } from "../projects/ProjectsManagementView";
import { MyTasksView } from "../tasks/MyTasksView";
import { ExecutionSnapshot } from "../navigator/ExecutionSnapshot";
import { Navigator } from "../navigator/Navigator";
import { navigationQuery } from "../../core/navigation/navigator";
import type { Action, EvaluationSelection } from "../../core/types/navigator";
import { TemplatesView } from "../templates/TemplatesView";

type NavKey = "tasks" | ModuleKey | "acl" | "platform_admin" | "cli";

interface WorkspaceShellProps {
  session: AuthSessionResponse;
  locale: Locale;
  apiStatus: ConnectionState;
  text: AppMessages;
  search: string;
  pathname: string;
  onNavigate: (nextPath: string, replace?: boolean) => void;
  onLocaleChange: (locale: Locale) => void;
  onSwitchWorkspace: (workspaceId: string) => void;
  onLogout: () => void;
  onRefreshSession: () => void;
}

const NAV_PATHS: Record<NavKey, string> = {
  tasks: "/tasks",
  projects: "/projects",
  templates: "/templates",
  datasets: "/datasets",
  exports: "/exports",
  runners: "/runners",
  evaluations: "/evaluations",
  acl: "/acl",
  platform_admin: "/admin",
  cli: "/cli",
};

const PATH_TO_NAV: Record<string, NavKey> = {
  "/tasks": "tasks",
  "/projects": "projects",
  "/templates": "templates",
  "/datasets": "datasets",
  "/exports": "exports",
  "/runners": "runners",
  "/evaluations": "evaluations",
  "/acl": "acl",
  "/admin": "platform_admin",
  "/cli": "cli",
};

const MODULE_ICONS: Record<ModuleKey, ReactNode> = {
  projects: <FolderKanban className="h-4 w-4" />,
  templates: <FileCode2 className="h-4 w-4" />,
  datasets: <Database className="h-4 w-4" />,
  exports: <Download className="h-4 w-4" />,
  runners: <Cpu className="h-4 w-4" />,
  evaluations: <Activity className="h-4 w-4" />,
};

function AsyncTasksSidebarButton({ isZh, collapsed }: { isZh: boolean; collapsed: boolean }) {
  const { activeCount, failedCount, jobs, openTimeline } = useAsyncJobs();
  const label = isZh ? "异步任务时间线" : "Async Timeline";
  if (collapsed) {
    return (
      <button
        type="button"
        title={label}
        aria-label={label}
        onClick={() => openTimeline(null)}
        className="group relative flex w-full items-center justify-center rounded-xl p-2.5 text-[#4b4661] transition-all hover:bg-cedar-surface-muted hover:text-cedar-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40"
      >
        <span className="text-cedar-subtle group-hover:text-cedar-primary">
          {activeCount > 0 ? (
            <Loader2 className="h-4 w-4 animate-spin text-cedar-primary" />
          ) : (
            <Clock className="h-4 w-4" />
          )}
        </span>
        {(activeCount > 0 || failedCount > 0) && (
          <span
            className={`absolute right-2 top-2 h-2 w-2 rounded-full ${
              failedCount > 0 ? "bg-red-500" : "bg-cedar-primary"
            }`}
          />
        )}
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={() => openTimeline(null)}
      className="group flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium text-[#4b4661] transition-all hover:bg-cedar-surface-muted hover:text-cedar-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40"
    >
      <span className="flex items-center gap-2.5 truncate">
        <span className="text-cedar-subtle group-hover:text-cedar-primary">
          {activeCount > 0 ? (
            <Loader2 className="h-4 w-4 animate-spin text-cedar-primary" />
          ) : (
            <Clock className="h-4 w-4" />
          )}
        </span>
        <span className="truncate">{label}</span>
      </span>
      <span className="flex items-center gap-1">
        {activeCount > 0 && (
          <span className="rounded-md bg-cedar-primary px-1.5 py-0.5 text-[10px] font-semibold text-white">
            {activeCount}
          </span>
        )}
        {failedCount > 0 && (
          <span className="rounded-md bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
            {failedCount}!
          </span>
        )}
        {activeCount === 0 && failedCount === 0 && jobs.length > 0 && (
          <span className="rounded-md bg-cedar-surface-muted px-1.5 py-0.5 text-[10px] font-semibold text-cedar-muted">
            {jobs.length}
          </span>
        )}
      </span>
    </button>
  );
}

export function WorkspaceShell({
  session,
  locale,
  apiStatus,
  text,
  pathname,
  search,
  onNavigate,
  onLocaleChange,
  onSwitchWorkspace,
  onLogout,
  onRefreshSession,
}: WorkspaceShellProps) {
  const isZh = locale === "zh-CN";
  const activeWorkspace =
    session.workspaces.find(ws => ws.id === session.active_workspace_id) ?? session.workspaces[0] ?? null;

  const hasDatasetsModule = Boolean(activeWorkspace?.modules.includes("datasets"));
  const hasExportsModule = Boolean(activeWorkspace?.modules.includes("exports"));

  // Show `exports` in sidebar whenever enabled and `datasets` is not enabled (or keep direct `/exports` route accessible)
  const sidebarModules = activeWorkspace
    ? MODULE_KEYS.filter(mod => {
        if (!activeWorkspace.modules.includes(mod)) return false;
        if (mod === "exports" && hasDatasetsModule) return false;
        return true;
      })
    : [];

  function isNavAllowed(key: NavKey): boolean {
    if (key === "cli") return true;
    if (key === "platform_admin") return session.user.is_platform_admin;
    if (!activeWorkspace) return false;
    if (key === "tasks") return true;
    if (key === "acl") return activeWorkspace.is_workspace_admin;
    return activeWorkspace.modules.includes(key);
  }

  function defaultNav(): NavKey {
    if (activeWorkspace) return "tasks";
    if (session.user.is_platform_admin) return "platform_admin";
    return "cli";
  }

  function resolveNavFromPath(path: string): NavKey {
    const candidate = PATH_TO_NAV[path];
    if (candidate && isNavAllowed(candidate)) return candidate;
    return defaultNav();
  }

  const [activeNav, setActiveNav] = useState<NavKey>(() => resolveNavFromPath(pathname));
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      // Deep-linked pages opened in a new tab (with query params) default to collapsed sidebar for max canvas width
      if (window.location.search && window.location.search.length > 1) {
        return true;
      }
      return localStorage.getItem("cedar_sidebar_collapsed") === "1";
    } catch {
      return false;
    }
  });

  function toggleSidebar() {
    setSidebarCollapsed(prev => {
      const next = !prev;
      try {
        localStorage.setItem("cedar_sidebar_collapsed", next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }

  useEffect(() => {
    const resolved = resolveNavFromPath(pathname);
    setActiveNav(resolved);
    const expectedPath = NAV_PATHS[resolved];
    if (pathname === "/" || pathname !== expectedPath) {
      onNavigate(expectedPath, true);
    }
  }, [pathname, activeWorkspace?.id, session.user.is_platform_admin]);

  function requestNavigation() {
    return window.dispatchEvent(new Event("cedar:before-navigate", { cancelable: true }));
  }

  function selectNav(key: NavKey) {
    if ((activeNav !== key || search) && !requestNavigation()) return;
    setActiveNav(key);
    onNavigate(NAV_PATHS[key], false);
  }

  // Drop the private panel and all pending callbacks on a cross-tab account change.
  // Leave the current editor mounted so a dirty form is never discarded by another tab.
  const [navigatorRevision, setNavigatorRevision] = useState(0);
  useEffect(() => {
    if (!session.navigator_enabled || typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel("cedar.session");
    channel.onmessage = () => setNavigatorRevision(value => value + 1);
    return () => channel.close();
  }, [session.navigator_enabled]);

  const [navigatorVersion, setNavigatorVersion] = useState<string | null>(null);
  const [selection, setSelection] = useState<EvaluationSelection | null>(null);

  function navigatorAction(action: Action): boolean {
    const query = navigationQuery(action);
    if (query === null || action.destination === "jobs" || !isNavAllowed(action.destination)) return false;
    const key = action.destination === "exports" && hasDatasetsModule ? "datasets" : action.destination;
    if ((key !== activeNav || query !== search) && !requestNavigation()) return false;
    setActiveNav(key);
    onNavigate(NAV_PATHS[key] + query);
    return true;
  }

  function navButton(key: NavKey, label: string, icon: ReactNode, badge?: string) {
    const active = activeNav === key;
    const href = NAV_PATHS[key];
    const handleClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) {
        return;
      }
      e.preventDefault();
      selectNav(key);
    };
    if (sidebarCollapsed) {
      return (
        <a
          key={key}
          href={href}
          aria-current={active ? "page" : undefined}
          aria-label={label}
          title={label}
          onClick={handleClick}
          className={`group flex w-full items-center justify-center rounded-xl p-2.5 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40 ${
            active
              ? "bg-cedar-primary-soft text-cedar-primary-hover shadow-[inset_0_0_0_1px_rgba(99,102,241,0.16)]"
              : "text-[#4b4661] hover:bg-cedar-surface-muted hover:text-cedar-ink"
          }`}
        >
          <span className={active ? "text-cedar-primary" : "text-cedar-subtle group-hover:text-cedar-primary"}>{icon}</span>
        </a>
      );
    }
    return (
      <a
        key={key}
        href={href}
        aria-current={active ? "page" : undefined}
        title={label}
        onClick={handleClick}
        className={`group flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40 ${
          active
            ? "bg-cedar-primary-soft text-cedar-primary-hover shadow-[inset_0_0_0_1px_rgba(99,102,241,0.16)]"
            : "text-[#4b4661] hover:bg-cedar-surface-muted hover:text-cedar-ink"
        }`}
      >
        <span className="flex items-center gap-2.5 truncate">
          <span className={active ? "text-cedar-primary" : "text-cedar-subtle group-hover:text-cedar-primary"}>{icon}</span>
          <span className="truncate">{label}</span>
        </span>
        {badge && (
          <span className="rounded-md bg-cedar-accent/12 px-1.5 py-0.5 text-[10px] font-semibold text-cedar-accent-strong">
            {badge}
          </span>
        )}
      </a>
    );
  }

  return (
    <PageState scope={[session.user.id,activeWorkspace?.id,activeNav,search].join(":")}>
    <AsyncJobsProvider workspaceId={activeWorkspace?.id ?? null} locale={locale}>
      <div className="flex h-screen w-screen overflow-hidden bg-cedar-bg">
        {/* Collapsible Left Sidebar */}
        <aside
          className={`flex shrink-0 flex-col border-r border-cedar-border bg-white transition-[width] duration-200 ease-out ${
            sidebarCollapsed ? "w-[68px]" : "w-[256px]"
          }`}
        >
          <header className={`space-y-3 border-b border-cedar-separator ${sidebarCollapsed ? "px-2.5 py-3.5" : "p-4"}`}>
            <div className={`flex items-center ${sidebarCollapsed ? "flex-col gap-2.5" : "justify-between"}`}>
              <div className="flex items-center gap-2.5">
                <div className="relative">
                  <img src="/favicon.svg" alt="CEDAR" className="h-7 w-7 shrink-0" />
                  {sidebarCollapsed && (
                    <span
                      title={text[apiStatus]}
                      className={`absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-white ${
                        apiStatus === "online" ? "bg-emerald-500" : "bg-red-500"
                      }`}
                    />
                  )}
                </div>
                {!sidebarCollapsed && (
                  <span className="text-base font-bold tracking-[0.14em] text-cedar-ink">CEDAR</span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {!sidebarCollapsed && (
                  <span
                    title={text[apiStatus]}
                    className={`h-2 w-2 rounded-full ${apiStatus === "online" ? "bg-emerald-500" : "bg-red-500"}`}
                  />
                )}
                <button
                  type="button"
                  onClick={toggleSidebar}
                  aria-label={
                    sidebarCollapsed
                      ? isZh ? "展开侧边栏" : "Expand sidebar"
                      : isZh ? "收起侧边栏" : "Collapse sidebar"
                  }
                  title={
                    sidebarCollapsed
                      ? isZh ? "展开侧边栏" : "Expand sidebar"
                      : isZh ? "收起侧边栏" : "Collapse sidebar"
                  }
                  className="flex h-7 w-7 items-center justify-center rounded-lg text-cedar-muted transition-colors hover:bg-cedar-surface-muted hover:text-cedar-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40"
                >
                  {sidebarCollapsed ? (
                    <PanelLeftOpen className="h-4 w-4" />
                  ) : (
                    <PanelLeftClose className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>

            {!sidebarCollapsed && (
              session.workspaces.length > 0 ? (
                <CedarSelect
                  ariaLabel={text.workspace}
                  size="sm"
                  className="w-full font-medium"
                  value={activeWorkspace?.id ?? ""}
                  onChange={id => { if (requestNavigation()) onSwitchWorkspace(id); }}
                  options={session.workspaces.map(ws => ({
                    value: ws.id,
                    label: `${ws.name} (${ws.slug})`,
                  }))}
                />
              ) : (
                <div className="rounded-xl bg-cedar-surface-muted px-3 py-2 text-xs text-cedar-muted">{text.noWorkspace}</div>
              )
            )}
          </header>

          <nav className={`flex-1 overflow-y-auto py-4 space-y-5 ${sidebarCollapsed ? "px-2" : "px-3"}`}>
            {activeWorkspace && (
              <div className="space-y-1">
                {!sidebarCollapsed && (
                  <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                    {isZh ? "工作台" : "Workspace"}
                  </div>
                )}
                {navButton("tasks", isZh ? "我的任务 (Tasks)" : "My Tasks", <ClipboardList className="h-4 w-4" />)}
                {sidebarModules.map(mod => navButton(mod, text.moduleLabels[mod], MODULE_ICONS[mod]))}
              </div>
            )}

            {(activeWorkspace?.is_workspace_admin || session.user.is_platform_admin) && (
              <div className="space-y-1">
                {!sidebarCollapsed ? (
                  <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                    {isZh ? "权限与管理 (ACL)" : "Access & Admin"}
                  </div>
                ) : (
                  <Separator className="my-2" />
                )}
                {activeWorkspace?.is_workspace_admin &&
                  navButton("acl", isZh ? "用户权限 (User ACL)" : "User ACL", <ShieldCheck className="h-4 w-4" />)}
                {session.user.is_platform_admin &&
                  navButton(
                    "platform_admin",
                    isZh ? "平台管理 (Admin)" : "Platform Admin",
                    <Shield className="h-4 w-4" />,
                    "ADMIN",
                  )}
              </div>
            )}

            <div className="space-y-1">
              {!sidebarCollapsed ? (
                <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                  {isZh ? "后台任务与工具" : "Background & Tools"}
                </div>
              ) : (
                <Separator className="my-2" />
              )}
              {activeWorkspace && <AsyncTasksSidebarButton isZh={isZh} collapsed={sidebarCollapsed} />}
              {session.oauth_grants_url && (
                <a href={session.oauth_grants_url} target="_blank" rel="noopener noreferrer"
                  title={grantMessages[locale].title}
                  className={`flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-cedar-muted hover:bg-cedar-surface-muted ${sidebarCollapsed ? "justify-center" : ""}`}>
                  <KeyRound className="size-4 shrink-0" aria-hidden />
                  <span className={sidebarCollapsed ? "sr-only" : ""}>{grantMessages[locale].title}</span>
                </a>
              )}
              {navButton("cli", isZh ? "CLI 客户端" : "CLI Client", <Terminal className="h-4 w-4" />)}
            </div>
          </nav>

          <div className={`border-t border-cedar-separator bg-cedar-surface-subtle ${sidebarCollapsed ? "p-2 space-y-2.5 flex flex-col items-center" : "p-3 space-y-3"}`}>
            {sidebarCollapsed ? (
              <>
                <button
                  type="button"
                  onClick={() => onLocaleChange(locale === "en" ? "zh-CN" : "en")}
                  title={text.language}
                  className="rounded-lg border border-cedar-border bg-cedar-surface px-2 py-1 text-[10px] font-semibold text-cedar-ink hover:bg-cedar-surface-muted"
                >
                  {locale === "en" ? "EN" : "中"}
                </button>
                <div
                  title={session.user.username}
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-cedar-primary to-cedar-accent text-xs font-bold text-white"
                >
                  {session.user.username.slice(0, 2).toUpperCase()}
                </div>
                <Button isIconOnly size="sm" variant="ghost" onPress={() => { if (requestNavigation()) onLogout(); }} aria-label={text.signOut}>
                  <LogOut className="h-4 w-4 text-cedar-muted" />
                </Button>
              </>
            ) : (
              <>
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-medium text-cedar-muted">{text.language}</span>
                  <div className="flex items-center rounded-lg border border-cedar-border bg-cedar-surface p-0.5">
                    <button
                      type="button"
                      aria-pressed={locale === "en"}
                      onClick={() => onLocaleChange("en")}
                      className={`rounded-md px-2 py-0.5 text-[11px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40 ${
                        locale === "en" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
                      }`}
                    >
                      EN
                    </button>
                    <button
                      type="button"
                      aria-pressed={locale === "zh-CN"}
                      onClick={() => onLocaleChange("zh-CN")}
                      className={`rounded-md px-2 py-0.5 text-[11px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cedar-primary/40 ${
                        locale === "zh-CN" ? "bg-cedar-primary-soft text-cedar-primary-hover" : "text-cedar-muted"
                      }`}
                    >
                      中文
                    </button>
                  </div>
                </div>

                <Separator />

                <div className="flex items-center justify-between gap-2 px-1">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-cedar-primary to-cedar-accent text-xs font-bold text-white">
                      {session.user.username.slice(0, 2).toUpperCase()}
                    </div>
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-cedar-ink">{session.user.username}</div>
                      <div className="flex items-center gap-1 mt-0.5">
                        {session.user.is_platform_admin && (
                          <Chip size="sm" variant="soft" color="accent" className="px-1.5 text-[10px]">
                            Root
                          </Chip>
                        )}
                        {activeWorkspace?.is_workspace_admin && (
                          <Chip size="sm" variant="soft" className="px-1.5 text-[10px]">
                            Admin
                          </Chip>
                        )}
                      </div>
                    </div>
                  </div>
                  <Button isIconOnly size="sm" variant="ghost" onPress={() => { if (requestNavigation()) onLogout(); }} aria-label={text.signOut}>
                    <LogOut className="h-4 w-4 text-cedar-muted" />
                  </Button>
                </div>
              </>
            )}
          </div>
        </aside>

        {/* Full-Width Scrollable Main Content */}
        <main data-cedar-page={activeNav} className="flex-1 min-w-0 overflow-y-auto px-8 py-7">
          <div className="mx-auto w-full max-w-[1440px]">
            {activeNav === "tasks" && activeWorkspace && (
              <MyTasksView key={activeWorkspace.id + search} workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "projects" && activeWorkspace && (
              <ProjectsManagementView isWorkspaceAdmin={activeWorkspace.is_workspace_admin} key={activeWorkspace.id + search} workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "templates" && activeWorkspace && (
              <TemplatesView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "datasets" && activeWorkspace && (
              <DatasetsView
                onNavigatorVersion={session.navigator_enabled ? setNavigatorVersion : undefined}
                key={activeWorkspace.id + search}
                workspaceId={activeWorkspace.id}
                isAdmin={Boolean(activeWorkspace.is_workspace_admin || session.user.is_platform_admin)}
                canExport={hasExportsModule}
                locale={locale}
              />
            )}
            {activeNav === "exports" && activeWorkspace && hasExportsModule && (
              <ExportsView workspaceId={activeWorkspace.id} locale={locale} canReadDatasets={hasDatasetsModule} />
            )}
            {activeNav === "runners" && activeWorkspace && (
              <RunnersView key={activeWorkspace.id+search} workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "evaluations" && activeWorkspace && (
              new URLSearchParams(search).get("tab")==="snapshot" ?
                <ExecutionSnapshot key={activeWorkspace.id+search} workspace={activeWorkspace.id} locale={locale}
                 query={search} select={setSelection} back={()=>selectNav("evaluations")} /> :
                <EvaluationsView key={activeWorkspace.id + search} onSelection={setSelection} workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "acl" && activeWorkspace && (
              <UserAclView
                workspaceId={activeWorkspace.id}
                isPlatformAdmin={session.user.is_platform_admin}
                locale={locale}
              />
            )}
            {activeNav === "platform_admin" && session.user.is_platform_admin && (
              <PlatformAdminView locale={locale} onWorkspacesChanged={onRefreshSession} />
            )}
            {activeNav === "cli" && <CliPage locale={locale} />}
          </div>
        </main>
            {activeWorkspace && session.navigator_enabled && (
              <Navigator
                key={[session.user.id, activeWorkspace.id, activeWorkspace.modules.join(","), activeWorkspace.is_workspace_admin, navigatorRevision].join(":")}
                workspace={activeWorkspace.id}
                workspaceName={activeWorkspace.name}
                pageName={activeNav==="tasks" ? isZh?"我的任务":"My tasks" :
                  activeNav==="acl" ? isZh?"权限管理":"Access" :
                  activeNav==="cli" ? "CLI" : activeNav==="platform_admin" ? isZh ? "平台管理" : "Platform admin" : text.moduleLabels[activeNav]}
                locale={locale}
                userId={session.user.id}
                page={activeNav === "cli" || activeNav === "platform_admin" ? null : activeNav}
                selection={activeNav === "evaluations" ? selection : null}
                versionId={activeNav === "datasets" ? navigatorVersion : null}
                navigate={navigatorAction}
              />
            )}

      </div>
    </AsyncJobsProvider>
    </PageState>
  );
}
