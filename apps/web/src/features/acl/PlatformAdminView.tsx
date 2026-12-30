import { useLocalLinks } from "../navigator/PageState";
import { useEffect, useMemo, useState } from "react";
import { Button, Chip, Input, Switch, Tabs } from "@heroui/react";
import { Building2, KeyRound, Plus, Shield, UserPlus, Users } from "lucide-react";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  activatePlatformUser,
  createPlatformUser,
  createPlatformWorkspace,
  deactivatePlatformUser,
  listPlatformUsers,
  listPlatformWorkspaces,
  resetPlatformUserPassword,
} from "../../core/api/acl";
import type { Locale } from "../../core/enums";
import type { UserProfile } from "../../core/types/access";

interface PlatformAdminViewProps {
  locale: Locale;
  onWorkspacesChanged?: () => void;
}

export function PlatformAdminView({ locale, onWorkspacesChanged }: PlatformAdminViewProps) {
  const isZh = locale === "zh-CN";
  const [tab, selectTab] = useState("users");
  useLocalLinks(useMemo(() => [
    { label: isZh ? "用户管理" : "Users", visit: () => selectTab("users") },
    { label: isZh ? "工作区管理" : "Workspaces", visit: () => selectTab("workspaces") },
  ], [isZh]));
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [workspaces, setWorkspaces] = useState<Array<{ id: string; display_id: number; slug: string; name: string }>>([]);
  const [error, setError] = useState<string | null>(null);

  // Create User Modal
  const [userModal, setUserModal] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [isPlatformAdmin, setIsPlatformAdmin] = useState(false);

  // Reset Password Modal
  const [resetTarget, setResetTarget] = useState<UserProfile | null>(null);
  const [newPassword, setNewPassword] = useState("");

  // Create Workspace Modal
  const [wsModal, setWsModal] = useState(false);
  const [wsSlug, setWsSlug] = useState("");
  const [wsName, setWsName] = useState("");

  async function refresh() {
    setError(null);
    const [uRes, wRes] = await Promise.all([listPlatformUsers(), listPlatformWorkspaces()]);
    if (uRes.ok) setUsers(uRes.data);
    else setError(uRes.error?.message ?? "Failed to load users");
    if (wRes.ok) setWorkspaces(wRes.data);
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function handleCreateUser() {
    setError(null);
    const res = await createPlatformUser({
      username: username.trim(),
      password,
      is_platform_admin: isPlatformAdmin,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create user");
      return;
    }
    setUserModal(false);
    setUsername("");
    setPassword("");
    setIsPlatformAdmin(false);
    await refresh();
  }

  async function handleToggleActive(user: UserProfile, active: boolean) {
    setError(null);
    const res = active ? await activatePlatformUser(user.id) : await deactivatePlatformUser(user.id);
    if (!res.ok) {
      setError(res.error?.message ?? "Action rejected");
      return;
    }
    await refresh();
  }

  async function handleResetPassword() {
    if (!resetTarget || newPassword.length < 8) return;
    setError(null);
    const res = await resetPlatformUserPassword(resetTarget.id, newPassword);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to reset password");
      return;
    }
    setResetTarget(null);
    setNewPassword("");
  }

  async function handleCreateWorkspace() {
    setError(null);
    const res = await createPlatformWorkspace({ slug: wsSlug.trim(), name: wsName.trim() });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create workspace");
      return;
    }
    setWsModal(false);
    setWsSlug("");
    setWsName("");
    await refresh();
    onWorkspacesChanged?.();
  }

  const userColumns: TableColumnDef<UserProfile>[] = [
    {
      key: "username",
      header: isZh ? "账号" : "Account",
      render: u => (
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-cedar-primary-soft text-xs font-semibold text-cedar-primary-hover">
            {u.username.slice(0, 2).toUpperCase()}
          </div>
          <div>
            <div className="font-semibold text-cedar-ink">{u.username}</div>
          </div>
        </div>
      ),
    },
    {
      key: "role",
      header: isZh ? "平台角色" : "Platform Role",
      render: u =>
        u.is_platform_admin ? (
          <Chip size="sm" variant="soft" color="accent">
            <Shield className="mr-1 inline h-3 w-3" />
            {isZh ? "平台管理员" : "Platform Admin"}
          </Chip>
        ) : (
          <Chip size="sm" variant="soft">
            {isZh ? "普通用户" : "Standard User"}
          </Chip>
        ),
    },
    {
      key: "status",
      header: isZh ? "账号状态" : "Status",
      align: "center",
      render: u => (
        <div className="flex items-center justify-center gap-2">
          <Switch size="sm" isSelected={u.is_active} onChange={v => void handleToggleActive(u, v)}>
            <Switch.Control>
              <Switch.Thumb />
            </Switch.Control>
          </Switch>
          <Chip size="sm" variant="soft" color={u.is_active ? "success" : "danger"}>
            {u.is_active ? (isZh ? "启用" : "Active") : isZh ? "已停用" : "Disabled"}
          </Chip>
        </div>
      ),
    },
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: u => (
        <Button size="sm" variant="secondary" onPress={() => setResetTarget(u)}>
          <KeyRound className="h-3.5 w-3.5" />
          {isZh ? "重置密码" : "Reset Password"}
        </Button>
      ),
    },
  ];

  const wsColumns: TableColumnDef<{ id: string; display_id: number; slug: string; name: string }>[] = [
    {
      key: "name",
      header: isZh ? "工作区名称" : "Workspace",
      render: w => <span className="font-semibold text-cedar-ink">{w.name}</span>,
    },
    {
      key: "slug",
      header: "Slug",
      render: w => (
        <Chip size="sm" variant="soft" color="accent">
          {w.slug}
        </Chip>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "平台管理中心 (Platform Admin)" : "Platform Administration"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "统一管理全平台用户账号、会话安全撤权与多工作区隔离。"
              : "Manage platform accounts, session revocation, password resets, and isolated workspaces."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="primary" size="sm" onPress={() => setUserModal(true)}>
            <UserPlus className="h-4 w-4" />
            {isZh ? "新建用户" : "New User"}
          </Button>
          <Button variant="secondary" size="sm" onPress={() => setWsModal(true)}>
            <Plus className="h-4 w-4" />
            {isZh ? "新建工作区" : "New Workspace"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <Tabs selectedKey={tab} onSelectionChange={key => selectTab(String(key))}>
        <Tabs.ListContainer>
          <Tabs.List aria-label="Platform Admin Tabs" className="bg-cedar-surface-muted p-1 rounded-xl">
            <Tabs.Tab id="users" className="px-4 py-1.5 text-sm font-medium">
              <Users className="mr-1.5 inline h-4 w-4" />
              {isZh ? "用户管理" : "Users"}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="workspaces" className="px-4 py-1.5 text-sm font-medium">
              <Building2 className="mr-1.5 inline h-4 w-4" />
              {isZh ? "工作区管理" : "Workspaces"}
              <Tabs.Indicator />
            </Tabs.Tab>
          </Tabs.List>
        </Tabs.ListContainer>

        <Tabs.Panel id="users" className="pt-4">
          <PaginatedTable
            rows={users}
            rowKey={u => u.id}
            columns={userColumns}
            locale={locale}
            searchPlaceholder={isZh ? "搜索用户名..." : "Search users..."}
            searchFilter={(u, q) => u.username.toLowerCase().includes(q)}
          />
        </Tabs.Panel>

        <Tabs.Panel id="workspaces" className="pt-4">
          <PaginatedTable
            rows={workspaces}
            rowKey={w => w.id}
            columns={wsColumns}
            locale={locale}
            searchPlaceholder={isZh ? "搜索工作区..." : "Search workspaces..."}
            searchFilter={(w, q) => w.name.toLowerCase().includes(q) || w.slug.toLowerCase().includes(q)}
          />
        </Tabs.Panel>
      </Tabs>

      <ModalDialog
        open={userModal}
        title={isZh ? "新建平台用户" : "Create Platform User"}
        onClose={() => setUserModal(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setUserModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={username.trim().length < 2 || password.length < 8}
              onPress={() => void handleCreateUser()}
            >
              {isZh ? "创建用户" : "Create User"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "用户名" : "Username"}</label>
            <Input value={username} onChange={e => setUsername(e.target.value)} placeholder="e.g. alice" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "初始密码（至少 8 位）" : "Password (min 8 chars)"}</label>
            <Input type="password" value={password} onChange={e => setPassword(e.target.value)} className="w-full" />
          </div>
          <div className="flex items-center justify-between rounded-xl border border-cedar-separator px-4 py-3">
            <span className="text-sm font-medium">{isZh ? "授予平台管理员权限" : "Platform Administrator"}</span>
            <Switch size="sm" isSelected={isPlatformAdmin} onChange={setIsPlatformAdmin}>
              <Switch.Control>
                <Switch.Thumb />
              </Switch.Control>
            </Switch>
          </div>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(resetTarget)}
        title={isZh ? `重置密码 · ${resetTarget?.username ?? ""}` : `Reset Password · ${resetTarget?.username ?? ""}`}
        subtitle={isZh ? "重置后该用户的 Web Cookie 与 CLI Token 将立即失效。" : "All existing Web and CLI sessions will be revoked immediately."}
        onClose={() => setResetTarget(null)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setResetTarget(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={newPassword.length < 8} onPress={() => void handleResetPassword()}>
              {isZh ? "确认重置" : "Reset Password"}
            </Button>
          </>
        }
      >
        <Input
          type="password"
          value={newPassword}
          onChange={e => setNewPassword(e.target.value)}
          placeholder={isZh ? "输入新密码（至少 8 位）" : "New password (min 8 chars)"}
          className="w-full"
        />
      </ModalDialog>

      <ModalDialog
        open={wsModal}
        title={isZh ? "新建工作区" : "Create Workspace"}
        onClose={() => setWsModal(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setWsModal(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!wsSlug.trim() || !wsName.trim()} onPress={() => void handleCreateWorkspace()}>
              {isZh ? "创建工作区" : "Create Workspace"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "工作区名称" : "Workspace Name"}</label>
            <Input value={wsName} onChange={e => setWsName(e.target.value)} placeholder="e.g. Speech Research" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">Slug (lowercase-hyphen)</label>
            <Input value={wsSlug} onChange={e => setWsSlug(e.target.value)} placeholder="e.g. speech-research" className="w-full" />
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
