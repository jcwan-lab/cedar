import { apiRequest } from "./client";

export class NavigatorError extends Error {
  constructor(readonly status: number) {
    super("Navigator request failed");
  }
}

export function navigatorClient(workspace: string) {
  return async function request<T>(
    path: string,
    method: "GET" | "POST" | "DELETE" | "PATCH" | "PUT" = "GET",
    body?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    const result = await apiRequest<T>(`/api/workspaces/${workspace}/navigator/${path}`, { method, body, signal });
    if (!result.ok) throw new NavigatorError(result.status);
    return result.data;
  };
}
