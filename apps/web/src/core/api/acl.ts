import type { ModuleKey } from "../enums";
import type { UserProfile, WorkspaceSummary } from "../types/access";
import { apiRequest, type ApiResult } from "./client";

export interface WorkspaceMemberRecord {
  display_id: number;
  workspace_id: string;
  user_id: string;
  username: string;
  is_workspace_admin: boolean;
  modules: ModuleKey[];
}

export interface WorkspaceGroupRecord {
  display_id: number;
  id: string;
  workspace_id: string;
  name: string;
  member_user_ids: string[];
}

export function listPlatformUsers(): Promise<ApiResult<UserProfile[]>> {
  return apiRequest<UserProfile[]>("/api/admin/users");
}

export function createPlatformUser(payload: {
  username: string;
  password: string;
  is_platform_admin: boolean;
}): Promise<ApiResult<UserProfile>> {
  return apiRequest<UserProfile>("/api/admin/users", { method: "POST", body: payload });
}

export function deactivatePlatformUser(userId: string): Promise<ApiResult<UserProfile>> {
  return apiRequest<UserProfile>(`/api/admin/users/${userId}/deactivate`, { method: "POST" });
}

export function activatePlatformUser(userId: string): Promise<ApiResult<UserProfile>> {
  return apiRequest<UserProfile>(`/api/admin/users/${userId}/activate`, { method: "POST" });
}

export function resetPlatformUserPassword(userId: string, password: string): Promise<ApiResult<UserProfile>> {
  return apiRequest<UserProfile>(`/api/admin/users/${userId}/reset-password`, {
    method: "POST",
    body: { password },
  });
}

export function listPlatformWorkspaces(): Promise<ApiResult<Array<Pick<WorkspaceSummary, "id" | "display_id" | "slug" | "name">>>> {
  return apiRequest("/api/admin/workspaces");
}

export function createPlatformWorkspace(payload: {
  slug: string;
  name: string;
}): Promise<ApiResult<Pick<WorkspaceSummary, "id" | "display_id" | "slug" | "name">>> {
  return apiRequest("/api/admin/workspaces", { method: "POST", body: payload });
}

export function listWorkspaceMembers(workspaceId: string): Promise<ApiResult<WorkspaceMemberRecord[]>> {
  return apiRequest<WorkspaceMemberRecord[]>(`/api/workspaces/${workspaceId}/members`);
}

export function upsertWorkspaceMember(
  workspaceId: string,
  payload: { user_id: string; is_workspace_admin: boolean },
): Promise<ApiResult<WorkspaceMemberRecord>> {
  return apiRequest<WorkspaceMemberRecord>(`/api/workspaces/${workspaceId}/members`, {
    method: "PUT",
    body: payload,
  });
}

export function removeWorkspaceMember(workspaceId: string, userId: string): Promise<ApiResult<void>> {
  return apiRequest<void>(`/api/workspaces/${workspaceId}/members/${userId}`, { method: "DELETE" });
}

export function setWorkspaceMemberModules(
  workspaceId: string,
  userId: string,
  modules: ModuleKey[],
): Promise<ApiResult<WorkspaceMemberRecord>> {
  return apiRequest<WorkspaceMemberRecord>(`/api/workspaces/${workspaceId}/members/${userId}/modules`, {
    method: "PUT",
    body: { modules },
  });
}

export function listWorkspaceGroups(workspaceId: string): Promise<ApiResult<WorkspaceGroupRecord[]>> {
  return apiRequest<WorkspaceGroupRecord[]>(`/api/workspaces/${workspaceId}/groups`);
}

export function createWorkspaceGroup(
  workspaceId: string,
  payload: { name: string },
): Promise<ApiResult<WorkspaceGroupRecord>> {
  return apiRequest<WorkspaceGroupRecord>(`/api/workspaces/${workspaceId}/groups`, {
    method: "POST",
    body: payload,
  });
}

export function updateWorkspaceGroup(
  workspaceId: string,
  groupId: string,
  payload: { name: string },
): Promise<ApiResult<WorkspaceGroupRecord>> {
  return apiRequest<WorkspaceGroupRecord>(`/api/workspaces/${workspaceId}/groups/${groupId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function addWorkspaceGroupMember(
  workspaceId: string,
  groupId: string,
  userId: string,
): Promise<ApiResult<WorkspaceGroupRecord>> {
  return apiRequest<WorkspaceGroupRecord>(`/api/workspaces/${workspaceId}/groups/${groupId}/members`, {
    method: "POST",
    body: { user_id: userId },
  });
}

export function removeWorkspaceGroupMember(
  workspaceId: string,
  groupId: string,
  userId: string,
): Promise<ApiResult<void>> {
  return apiRequest<void>(`/api/workspaces/${workspaceId}/groups/${groupId}/members/${userId}`, {
    method: "DELETE",
  });
}

export function grantDatasetFolderMember(
  workspaceId: string,
  folderId: string,
  userId: string,
): Promise<ApiResult<{ id: string; auto_granted_ancestor_ids: string[] }>> {
  return apiRequest(`/api/workspaces/${workspaceId}/dataset-folders/${folderId}/members`, {
    method: "POST",
    body: { user_id: userId },
  });
}

export function revokeDatasetFolderMember(
  workspaceId: string,
  folderId: string,
  userId: string,
): Promise<ApiResult<{ id: string }>> {
  return apiRequest(`/api/workspaces/${workspaceId}/dataset-folders/${folderId}/members/${userId}`, {
    method: "DELETE",
  });
}
