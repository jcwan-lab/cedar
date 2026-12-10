import { CLIENT_TYPES } from "../enums";
import type {
  AuthSessionResponse,
  HealthResponse,
  LoginRequest,
  SwitchWorkspaceRequest,
} from "../types/access";
import { apiRequest, type ApiResult } from "./client";

export function fetchHealth(signal?: AbortSignal): Promise<ApiResult<HealthResponse>> {
  return apiRequest<HealthResponse>("/api/health", { method: "GET", signal });
}

export function fetchAuthSession(signal?: AbortSignal): Promise<ApiResult<AuthSessionResponse>> {
  return apiRequest<AuthSessionResponse>("/api/auth/session", { method: "GET", signal });
}

export function loginWithPassword(
  username: string,
  password: string,
): Promise<ApiResult<AuthSessionResponse>> {
  const payload: LoginRequest = {
    username,
    password,
    client_type: CLIENT_TYPES.WEB,
  };
  return apiRequest<AuthSessionResponse>("/api/auth/login", { method: "POST", body: payload });
}

export function switchWorkspace(workspaceId: string): Promise<ApiResult<AuthSessionResponse>> {
  const payload: SwitchWorkspaceRequest = { workspace_id: workspaceId };
  return apiRequest<AuthSessionResponse>("/api/auth/active-workspace", {
    method: "POST",
    body: payload,
  });
}

export function logoutSession(): Promise<ApiResult<void>> {
  return apiRequest<void>("/api/auth/logout", { method: "POST" });
}
