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
  Loader2,
  LogOut,
  Shield,
  ShieldCheck,
  Terminal,
} from "lucide-react";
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
import { TemplatesView } from "../templates/TemplatesView";

type NavKey = "tasks" | ModuleKey | "acl" | "platform_admin" | "cli";

interface WorkspaceShellProps {
  session: AuthSessionResponse;
  locale: Locale;
  apiStatus: ConnectionState;
  text: AppMessages;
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

function AsyncTasksSidebarButton({ isZh }: { isZh: boolean }) {
  const { activeCount, failedCount, jobs, openTimeline } = useAsyncJobs();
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
        <span className="truncate">{isZh ? "异步任务时间线" : "Async Timeline"}</span>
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

  useEffect(() => {
    const resolved = resolveNavFromPath(pathname);
    setActiveNav(resolved);
    const expectedPath = NAV_PATHS[resolved];
    if (pathname === "/" || pathname !== expectedPath) {
      onNavigate(expectedPath, true);
    }
  }, [pathname, activeWorkspace?.id, session.user.is_platform_admin]);

  function selectNav(key: NavKey) {
    setActiveNav(key);
    onNavigate(NAV_PATHS[key], false);
  }

  function navButton(key: NavKey, label: string, icon: ReactNode, badge?: string) {
    const active = activeNav === key;
    return (
      <button
        key={key}
        type="button"
        aria-current={active ? "page" : undefined}
        title={label}
        onClick={() => selectNav(key)}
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
      </button>
    );
  }

  return (
    <AsyncJobsProvider workspaceId={activeWorkspace?.id ?? null} locale={locale}>
      <div className="flex h-screen w-screen overflow-hidden bg-cedar-bg">
        {/* Fixed Left Sidebar */}
        <aside className="flex w-[256px] shrink-0 flex-col border-r border-cedar-border bg-white">
          <div className="space-y-3 border-b border-cedar-separator p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <img src="/favicon.svg" alt="CEDAR" className="h-7 w-7" />
                <span className="text-base font-bold tracking-[0.14em] text-cedar-ink">CEDAR</span>
              </div>
              <span
                title={text[apiStatus]}
                className={`h-2 w-2 rounded-full ${apiStatus === "online" ? "bg-emerald-500" : "bg-red-500"}`}
              />
            </div>

            {session.workspaces.length > 0 ? (
              <CedarSelect
                ariaLabel={text.workspace}
                size="sm"
                className="w-full font-medium"
                value={activeWorkspace?.id ?? ""}
                onChange={onSwitchWorkspace}
                options={session.workspaces.map(ws => ({
                  value: ws.id,
                  label: `${ws.name} (${ws.slug})`,
                }))}
              />
            ) : (
              <div className="rounded-xl bg-cedar-surface-muted px-3 py-2 text-xs text-cedar-muted">{text.noWorkspace}</div>
            )}
          </div>

          <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
            {activeWorkspace && (
              <div className="space-y-1">
                <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                  {isZh ? "工作台" : "Workspace"}
                </div>
                {navButton("tasks", isZh ? "我的任务 (Tasks)" : "My Tasks", <ClipboardList className="h-4 w-4" />)}
                {sidebarModules.map(mod => navButton(mod, text.moduleLabels[mod], MODULE_ICONS[mod]))}
              </div>
            )}

            {(activeWorkspace?.is_workspace_admin || session.user.is_platform_admin) && (
              <div className="space-y-1">
                <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                  {isZh ? "权限与管理 (ACL)" : "Access & Admin"}
                </div>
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
              <div className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-cedar-subtle">
                {isZh ? "后台任务与工具" : "Background & Tools"}
              </div>
              {activeWorkspace && <AsyncTasksSidebarButton isZh={isZh} />}
              {navButton("cli", isZh ? "CLI 客户端" : "CLI Client", <Terminal className="h-4 w-4" />)}
            </div>
          </nav>

          <div className="border-t border-cedar-separator p-3 space-y-3 bg-cedar-surface-subtle">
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
              <Button isIconOnly size="sm" variant="ghost" onPress={onLogout} aria-label={text.signOut}>
                <LogOut className="h-4 w-4 text-cedar-muted" />
              </Button>
            </div>
          </div>
        </aside>

        {/* Full-Width Scrollable Main Content */}
        <main className="flex-1 min-w-0 overflow-y-auto px-8 py-7">
          <div className="mx-auto w-full max-w-[1440px]">
            {activeNav === "tasks" && activeWorkspace && (
              <MyTasksView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "projects" && activeWorkspace && (
              <ProjectsManagementView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "templates" && activeWorkspace && (
              <TemplatesView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "datasets" && activeWorkspace && (
              <DatasetsView
                workspaceId={activeWorkspace.id}
                isAdmin={Boolean(activeWorkspace.is_workspace_admin || session.user.is_platform_admin)}
                canExport={hasExportsModule}
                locale={locale}
              />
            )}
            {activeNav === "exports" && activeWorkspace && hasExportsModule && (
              <ExportsView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "runners" && activeWorkspace && (
              <RunnersView workspaceId={activeWorkspace.id} locale={locale} />
            )}
            {activeNav === "evaluations" && activeWorkspace && (
              <EvaluationsView workspaceId={activeWorkspace.id} locale={locale} />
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
      </div>
    </AsyncJobsProvider>
  );
}
