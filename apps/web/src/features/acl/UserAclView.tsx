import { useEffect, useState } from "react";
import { Button, Chip, Input, Switch, Tabs } from "@heroui/react";
import { FolderLock, Plus, ShieldCheck, Trash2, UserPlus, Users } from "lucide-react";
import { ModalDialog } from "../../components/ModalSheet";
import { PaginatedTable, type TableColumnDef } from "../../components/PaginatedTable";
import {
  addWorkspaceGroupMember,
  createWorkspaceGroup,
  grantDatasetFolderMember,
  listPlatformUsers,
  listWorkspaceGroups,
  listWorkspaceMembers,
  removeWorkspaceGroupMember,
  removeWorkspaceMember,
  revokeDatasetFolderMember,
  setWorkspaceMemberModules,
  updateWorkspaceGroup,
  upsertWorkspaceMember,
  type WorkspaceGroupRecord,
  type WorkspaceMemberRecord,
} from "../../core/api/acl";
import { fetchDatasetFolders } from "../../core/api/datasets";
import { MODULE_KEYS, type Locale, type ModuleKey } from "../../core/enums";
import type { UserProfile } from "../../core/types/access";
import type { DatasetFolder } from "../../core/types/datasets";

interface UserAclViewProps {
  workspaceId: string;
  isPlatformAdmin: boolean;
  locale: Locale;
}

const MOD_LABELS: Record<Locale, Record<ModuleKey, string>> = {
  en: {
    projects: "Projects",
    templates: "Templates",
    datasets: "Datasets",
    exports: "Exports",
    runners: "Runners",
    evaluations: "Evaluations",
  },
  "zh-CN": {
    projects: "标注项目",
    templates: "模板",
    datasets: "数据集",
    exports: "导出",
    runners: "Runner",
    evaluations: "评估",
  },
};

export function UserAclView({ workspaceId, isPlatformAdmin, locale }: UserAclViewProps) {
  const isZh = locale === "zh-CN";
  const [members, setMembers] = useState<WorkspaceMemberRecord[]>([]);
  const [allUsers, setAllUsers] = useState<UserProfile[]>([]);
  const [folders, setFolders] = useState<DatasetFolder[]>([]);
  const [groups, setGroups] = useState<WorkspaceGroupRecord[]>([]);
  const [selectedFolderId, setSelectedFolderId] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add Member modal
  const [addMemberOpen, setAddMemberOpen] = useState(false);
  const [pickedUserId, setPickedUserId] = useState("");
  const [pickedIsAdmin, setPickedIsAdmin] = useState(false);

  // Create / Edit Group modal
  const [groupModalOpen, setGroupModalOpen] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [groupDesc, setGroupDesc] = useState("");
  const [editingGroup, setEditingGroup] = useState<WorkspaceGroupRecord | null>(null);
  const [editGroupName, setEditGroupName] = useState("");
  const [editGroupDesc, setEditGroupDesc] = useState("");

  // Folder grant state
  const [grantUserId, setGrantUserId] = useState("");
  const [groupAddUserByGroup, setGroupAddUserByGroup] = useState<Record<string, string>>({});

  async function refresh() {
    setError(null);
    const [mRes, fRes, gRes, uRes] = await Promise.all([
      listWorkspaceMembers(workspaceId),
      fetchDatasetFolders(workspaceId),
      listWorkspaceGroups(workspaceId),
      isPlatformAdmin ? listPlatformUsers() : Promise.resolve({ ok: false as const, status: 403, error: null }),
    ]);
    if (mRes.ok) setMembers(mRes.data);
    else setError(mRes.error?.message ?? "Failed to load members");
    if (fRes.ok) {
      setFolders(fRes.data);
      if (fRes.data[0] && !selectedFolderId) setSelectedFolderId(fRes.data[0].id);
    }
    if (gRes.ok) setGroups(gRes.data);
    if (uRes.ok) setAllUsers(uRes.data);
  }

  useEffect(() => {
    void refresh();
  }, [workspaceId]);

  const memberNameById = new Map(members.map(m => [m.user_id, m.username]));

  async function handleToggleModule(member: WorkspaceMemberRecord, mod: ModuleKey, enabled: boolean) {
    setError(null);
    const next = enabled
      ? Array.from(new Set([...member.modules, mod]))
      : member.modules.filter(m => m !== mod);
    const res = await setWorkspaceMemberModules(workspaceId, member.user_id, next);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to update module permission");
      return;
    }
    setMembers(prev => prev.map(m => (m.user_id === member.user_id ? res.data : m)));
  }

  async function handleToggleWsAdmin(member: WorkspaceMemberRecord, isAdmin: boolean) {
    setError(null);
    const res = await upsertWorkspaceMember(workspaceId, {
      user_id: member.user_id,
      is_workspace_admin: isAdmin,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to update admin role");
      return;
    }
    setMembers(prev => prev.map(m => (m.user_id === member.user_id ? res.data : m)));
  }

  async function handleAddMember() {
    if (!pickedUserId) return;
    const res = await upsertWorkspaceMember(workspaceId, {
      user_id: pickedUserId,
      is_workspace_admin: pickedIsAdmin,
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to add member");
      return;
    }
    setAddMemberOpen(false);
    setPickedUserId("");
    setPickedIsAdmin(false);
    await refresh();
  }

  async function handleCreateGroup() {
    if (!groupName.trim()) return;
    const res = await createWorkspaceGroup(workspaceId, {
      name: groupName.trim(),
      description: groupDesc.trim(),
    });
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to create group");
      return;
    }
    setGroupModalOpen(false);
    setGroupName("");
    setGroupDesc("");
    await refresh();
  }

  async function handleGrantFolder() {
    if (!selectedFolderId || !grantUserId) return;
    setNotice(null);
    const res = await grantDatasetFolderMember(workspaceId, selectedFolderId, grantUserId);
    if (!res.ok) {
      setError(res.error?.message ?? "Failed to grant folder access");
      return;
    }
    if (res.data.auto_granted_ancestor_ids.length > 0) {
      setNotice(
        isZh
          ? `已授权目录，并自动补授 ${res.data.auto_granted_ancestor_ids.length} 个父目录权限。`
          : `Granted access and auto-granted ${res.data.auto_granted_ancestor_ids.length} ancestor folder(s).`,
      );
    }
    setGrantUserId("");
    await refresh();
  }

  const memberColumns: TableColumnDef<WorkspaceMemberRecord>[] = [
    {
      key: "user",
      header: isZh ? "成员" : "Member",
      render: m => (
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-cedar-primary-soft text-xs font-semibold text-cedar-primary-hover">
            {m.username.slice(0, 2).toUpperCase()}
          </div>
          <div>
            <div className="font-semibold text-cedar-ink">{m.username}</div>
            <div className="text-xs text-cedar-subtle">{m.user_id.slice(0, 8)}</div>
          </div>
        </div>
      ),
    },
    {
      key: "ws_admin",
      header: isZh ? "工作区管理员" : "WS Admin",
      align: "center",
      render: m => (
        <div className="flex justify-center">
          <Switch size="sm" isSelected={m.is_workspace_admin} onChange={v => void handleToggleWsAdmin(m, v)}>
            <Switch.Control>
              <Switch.Thumb />
            </Switch.Control>
          </Switch>
        </div>
      ),
    },
    ...MODULE_KEYS.map<TableColumnDef<WorkspaceMemberRecord>>(mod => ({
      key: `mod_${mod}`,
      header: MOD_LABELS[locale][mod],
      align: "center",
      render: m => (
        <div className="flex justify-center">
          <Switch
            size="sm"
            isDisabled={m.is_workspace_admin}
            isSelected={m.is_workspace_admin || m.modules.includes(mod)}
            onChange={v => void handleToggleModule(m, mod, v)}
          >
            <Switch.Control>
              <Switch.Thumb />
            </Switch.Control>
          </Switch>
        </div>
      ),
    })),
    {
      key: "actions",
      header: isZh ? "操作" : "Actions",
      align: "right",
      render: m => (
        <Button
          size="sm"
          variant="danger-soft"
          onPress={() => void removeWorkspaceMember(workspaceId, m.user_id).then(refresh)}
        >
          <Trash2 className="h-3.5 w-3.5" />
          {isZh ? "移除" : "Remove"}
        </Button>
      ),
    },
  ];

  const groupColumns: TableColumnDef<WorkspaceGroupRecord>[] = [
    {
      key: "name",
      header: isZh ? "人员组名称" : "Group",
      render: g => (
        <div>
          <div className="font-semibold text-cedar-ink">{g.name}</div>
          <div className="text-xs text-cedar-muted">{g.description || "—"}</div>
        </div>
      ),
    },
    {
      key: "members",
      header: isZh ? "组内成员" : "Members",
      render: g => (
        <div className="flex flex-wrap gap-1.5">
          {g.member_user_ids.length === 0 ? (
            <span className="text-xs text-cedar-subtle">{isZh ? "暂无成员" : "No members"}</span>
          ) : (
            g.member_user_ids.map(uid => (
              <Chip key={uid} size="sm" variant="soft" color="accent">
                {memberNameById.get(uid) ?? uid.slice(0, 8)}
                <button
                  type="button"
                  className="ml-1.5 text-cedar-muted hover:text-[#ef4444]"
                  onClick={() => void removeWorkspaceGroupMember(workspaceId, g.id, uid).then(refresh)}
                >
                  ×
                </button>
              </Chip>
            ))
          )}
        </div>
      ),
    },
    {
      key: "add",
      header: isZh ? "添加成员" : "Assign Member",
      align: "right",
      render: g => (
        <div className="flex items-center justify-end gap-2">
          <select
            className="cedar-select !py-1.5 !text-xs"
            value={groupAddUserByGroup[g.id] ?? ""}
            onChange={e => setGroupAddUserByGroup(prev => ({ ...prev, [g.id]: e.target.value }))}
          >
            <option value="">{isZh ? "选择成员..." : "Select member..."}</option>
            {members
              .filter(m => !g.member_user_ids.includes(m.user_id))
              .map(m => (
                <option key={m.user_id} value={m.user_id}>
                  {m.username}
                </option>
              ))}
          </select>
          <Button
            size="sm"
            variant="ghost"
            onPress={() => {
              setEditingGroup(g);
              setEditGroupName(g.name);
              setEditGroupDesc(g.description ?? "");
            }}
          >
            {isZh ? "编辑" : "Edit"}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            isDisabled={!groupAddUserByGroup[g.id]}
            onPress={() =>
              void addWorkspaceGroupMember(workspaceId, g.id, groupAddUserByGroup[g.id]).then(() => {
                setGroupAddUserByGroup(prev => ({ ...prev, [g.id]: "" }));
                return refresh();
              })
            }
          >
            <Plus className="h-3.5 w-3.5" />
          </Button>
        </div>
      ),
    },
  ];

  const selectedFolder = folders.find(f => f.id === selectedFolderId) ?? null;
  const candidateUsers = allUsers.filter(u => !members.some(m => m.user_id === u.id));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-cedar-ink">
            {isZh ? "工作区权限控制 (User ACL)" : "Workspace Access Control (User ACL)"}
          </h1>
          <p className="mt-1 text-sm text-cedar-muted">
            {isZh
              ? "可视化配置成员模块权限矩阵、数据集目录继承授权与标注/审核人员组。"
              : "Manage member module switches, inherited dataset folder access, and annotation/review groups."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="primary" size="sm" onPress={() => setAddMemberOpen(true)}>
            <UserPlus className="h-4 w-4" />
            {isZh ? "添加成员" : "Add Member"}
          </Button>
          <Button variant="secondary" size="sm" onPress={() => setGroupModalOpen(true)}>
            <Users className="h-4 w-4" />
            {isZh ? "新建人员组" : "New Group"}
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {notice && (
        <div className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-700">
          {notice}
        </div>
      )}

      <Tabs defaultSelectedKey="matrix">
        <Tabs.ListContainer>
          <Tabs.List aria-label="User ACL Sections" className="bg-cedar-surface-muted p-1 rounded-xl">
            <Tabs.Tab id="matrix" className="px-4 py-1.5 text-sm font-medium">
              <ShieldCheck className="mr-1.5 inline h-4 w-4" />
              {isZh ? "成员与模块权限矩阵" : "Members & Module Matrix"}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="folders" className="px-4 py-1.5 text-sm font-medium">
              <FolderLock className="mr-1.5 inline h-4 w-4" />
              {isZh ? "数据集目录继承 ACL" : "Dataset Folder ACL"}
              <Tabs.Indicator />
            </Tabs.Tab>
            <Tabs.Tab id="groups" className="px-4 py-1.5 text-sm font-medium">
              <Users className="mr-1.5 inline h-4 w-4" />
              {isZh ? "人员组管理" : "Workspace Groups"}
              <Tabs.Indicator />
            </Tabs.Tab>
          </Tabs.List>
        </Tabs.ListContainer>

        <Tabs.Panel id="matrix" className="pt-4">
          <PaginatedTable
            rows={members}
            rowKey={m => m.user_id}
            columns={memberColumns}
            locale={locale}
            searchPlaceholder={isZh ? "按用户名搜索成员..." : "Search member username..."}
            searchFilter={(m, q) => m.username.toLowerCase().includes(q)}
          />
        </Tabs.Panel>

        <Tabs.Panel id="folders" className="pt-4">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="lg:col-span-5 rounded-2xl border border-cedar-border bg-white p-5 space-y-2">
              <h3 className="text-sm font-semibold text-cedar-ink">
                {isZh ? "数据集目录树" : "Dataset Folder Tree"}
              </h3>
              {folders.length === 0 ? (
                <p className="text-xs text-cedar-muted py-4">{isZh ? "尚未创建目录" : "No folders yet."}</p>
              ) : (
                <div className="space-y-1.5 pt-2">
                  {folders.map(f => {
                    const active = f.id === selectedFolderId;
                    return (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setSelectedFolderId(f.id)}
                        className={`flex w-full items-center justify-between rounded-xl px-3.5 py-2.5 text-left text-sm transition-colors ${
                          active
                            ? "bg-cedar-primary-soft font-semibold text-cedar-primary-hover"
                            : "text-cedar-ink hover:bg-[#f8f7fc]"
                        }`}
                      >
                        <span className="flex items-center gap-2">
                          <FolderLock className="h-4 w-4 shrink-0" />
                          {f.parent_id ? `↳ ${f.name}` : f.name}
                        </span>
                        <Chip size="sm" variant="soft">
                          {f.member_user_ids.length}
                        </Chip>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="lg:col-span-7 rounded-2xl border border-cedar-border bg-white p-5 space-y-4">
              {selectedFolder ? (
                <>
                  <div>
                    <h3 className="text-sm font-semibold text-cedar-ink">{selectedFolder.name}</h3>
                    <p className="mt-1 text-xs text-cedar-muted">
                      {isZh
                        ? "授权子目录会自动补授缺失的父目录权限；撤回父目录权限会同事务级联收回全部子目录权限。"
                        : "Granting a child folder auto-grants missing ancestor folders; revoking a parent atomically revokes all descendants."}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <select
                      className="cedar-select flex-1"
                      value={grantUserId}
                      onChange={e => setGrantUserId(e.target.value)}
                    >
                      <option value="">{isZh ? "选择工作区成员进行授权..." : "Select workspace member to grant..."}</option>
                      {members
                        .filter(m => !selectedFolder.member_user_ids.includes(m.user_id))
                        .map(m => (
                          <option key={m.user_id} value={m.user_id}>
                            {m.username}
                          </option>
                        ))}
                    </select>
                    <Button variant="primary" size="sm" isDisabled={!grantUserId} onPress={() => void handleGrantFolder()}>
                      {isZh ? "授权访问" : "Grant Access"}
                    </Button>
                  </div>

                  <div className="space-y-2 pt-2">
                    <div className="text-xs font-semibold uppercase tracking-wider text-cedar-muted">
                      {isZh ? "已授权成员（工作区管理员默认拥有全部目录权限）" : "Explicitly Authorized Members (WS Admins have full access)"}
                    </div>
                    {selectedFolder.member_user_ids.length === 0 ? (
                      <p className="text-xs text-cedar-subtle py-3">
                        {isZh ? "暂无显式授权成员（新子目录默认空成员）。" : "No explicit members (new child folders start empty)."}
                      </p>
                    ) : (
                      <div className="divide-y divide-[#f0eef7] rounded-xl border border-cedar-separator">
                        {selectedFolder.member_user_ids.map(uid => (
                          <div key={uid} className="flex items-center justify-between px-4 py-2.5 text-sm">
                            <span className="font-medium">{memberNameById.get(uid) ?? uid}</span>
                            <Button
                              size="sm"
                              variant="danger-soft"
                              onPress={() => void revokeDatasetFolderMember(workspaceId, selectedFolder.id, uid).then(refresh)}
                            >
                              {isZh ? "撤回权限" : "Revoke"}
                            </Button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <p className="text-sm text-cedar-muted">{isZh ? "请从左侧选择一个目录。" : "Select a folder on the left."}</p>
              )}
            </div>
          </div>
        </Tabs.Panel>

        <Tabs.Panel id="groups" className="pt-4">
          <PaginatedTable
            rows={groups}
            rowKey={g => g.id}
            columns={groupColumns}
            locale={locale}
            searchPlaceholder={isZh ? "搜索人员组..." : "Search groups..."}
            searchFilter={(g, q) => g.name.toLowerCase().includes(q)}
          />
        </Tabs.Panel>
      </Tabs>

      {/* Add Member Modal */}
      <ModalDialog
        open={addMemberOpen}
        title={isZh ? "添加工作区成员" : "Add Workspace Member"}
        onClose={() => setAddMemberOpen(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setAddMemberOpen(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!pickedUserId} onPress={() => void handleAddMember()}>
              {isZh ? "确认添加" : "Add Member"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "选择平台用户" : "Select User"}</label>
            {candidateUsers.length > 0 ? (
              <select
                className="cedar-select w-full"
                value={pickedUserId}
                onChange={e => setPickedUserId(e.target.value)}
              >
                <option value="">{isZh ? "请选择用户..." : "Choose user..."}</option>
                {candidateUsers.map(u => (
                  <option key={u.id} value={u.id}>
                    {u.username} {u.is_active ? "" : "(Disabled)"}
                  </option>
                ))}
              </select>
            ) : (
              <Input
                value={pickedUserId}
                onChange={e => setPickedUserId(e.target.value)}
                placeholder={isZh ? "输入用户 ID" : "Enter User ID"}
                className="w-full"
              />
            )}
          </div>
          <div className="flex items-center justify-between rounded-xl border border-cedar-separator px-4 py-3">
            <div>
              <div className="text-sm font-medium text-cedar-ink">
                {isZh ? "设为工作区管理员" : "Workspace Admin"}
              </div>
              <div className="text-xs text-cedar-muted">
                {isZh ? "默认拥有本工作区全部模块与目录管理权限" : "Grants full access to all modules & folders in this workspace"}
              </div>
            </div>
            <Switch size="sm" isSelected={pickedIsAdmin} onChange={setPickedIsAdmin}>
              <Switch.Control>
                <Switch.Thumb />
              </Switch.Control>
            </Switch>
          </div>
        </div>
      </ModalDialog>

      {/* Create Group Modal */}
      <ModalDialog
        open={groupModalOpen}
        title={isZh ? "新建工作区人员组" : "Create Workspace Group"}
        onClose={() => setGroupModalOpen(false)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setGroupModalOpen(false)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button variant="primary" size="sm" isDisabled={!groupName.trim()} onPress={() => void handleCreateGroup()}>
              {isZh ? "创建" : "Create"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "组名称" : "Group Name"}</label>
            <Input value={groupName} onChange={e => setGroupName(e.target.value)} placeholder="e.g. ASR Annotators" className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "描述" : "Description"}</label>
            <Input value={groupDesc} onChange={e => setGroupDesc(e.target.value)} placeholder={isZh ? "可选说明" : "Optional description"} className="w-full" />
          </div>
        </div>
      </ModalDialog>
      {/* Edit Group Modal */}
      <ModalDialog
        open={Boolean(editingGroup)}
        title={isZh ? "编辑人员组" : "Edit Workspace Group"}
        onClose={() => setEditingGroup(null)}
        footer={
          <>
            <Button variant="ghost" size="sm" onPress={() => setEditingGroup(null)}>
              {isZh ? "取消" : "Cancel"}
            </Button>
            <Button
              variant="primary"
              size="sm"
              isDisabled={!editGroupName.trim()}
              onPress={() => {
                if (!editingGroup) return;
                void updateWorkspaceGroup(workspaceId, editingGroup.id, {
                  name: editGroupName.trim(),
                  description: editGroupDesc.trim(),
                }).then(res => {
                  if (!res.ok) {
                    setError(res.error?.message ?? "Failed to update group");
                    return;
                  }
                  setEditingGroup(null);
                  setNotice(isZh ? `已更新人员组「${res.data.name}」` : `Updated group "${res.data.name}"`);
                  return refresh();
                });
              }}
            >
              {isZh ? "保存" : "Save"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "人员组名称" : "Group Name"}</label>
            <Input value={editGroupName} onChange={e => setEditGroupName(e.target.value)} className="w-full" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-semibold text-cedar-muted">{isZh ? "说明" : "Description"}</label>
            <Input value={editGroupDesc} onChange={e => setEditGroupDesc(e.target.value)} className="w-full" />
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
