import type { ClientType, ModuleKey } from "../enums";

export interface ErrorResponse {
  code: string;
  message: string;
  details?: Array<Record<string, unknown>>;
}

export interface HealthResponse {
  status: "ok";
}

export interface UserProfile {
  display_id: number;
  id: string;
  username: string;
  is_active: boolean;
  is_platform_admin: boolean;
}

export interface WorkspaceSummary {
  display_id: number;
  id: string;
  slug: string;
  name: string;
  is_workspace_admin: boolean;
  modules: ModuleKey[];
}

export interface AuthSessionResponse {
  navigator_enabled?: boolean;
  oauth_grants_url?: string | null;
  user: UserProfile;
  client_type: ClientType;
  active_workspace_id: string | null;
  workspaces: WorkspaceSummary[];
  access_token?: string | null;
  csrf_token?: string | null;
  expires_at: string;
}

export interface LoginRequest {
  username: string;
  password: string;
  client_type: ClientType;
}

export interface SwitchWorkspaceRequest {
  workspace_id: string;
}
