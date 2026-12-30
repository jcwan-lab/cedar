import type { ErrorResponse } from "../types/access";

const CSRF_COOKIE_NAME = "cedar_csrf";
const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const AUTH_PATHS_SKIP_UNAUTHORIZED_EVENT = new Set(["/api/auth/login", "/api/auth/session", "/api/auth/logout"]);

type UnauthorizedListener = () => void;
const unauthorizedListeners = new Set<UnauthorizedListener>();

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function maybeNotifyUnauthorized(path: string, status: number): void {
  if (status !== 401) return;
  const basePath = path.split("?")[0];
  if (AUTH_PATHS_SKIP_UNAUTHORIZED_EVENT.has(basePath)) return;
  for (const listener of unauthorizedListeners) {
    listener();
  }
}

export type ApiResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; error: ErrorResponse | null };

export function readCookie(name: string): string | null {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

interface ApiOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
}

export async function apiResponse(
  path: string,
  options: ApiOptions,
  accept: "application/json" | "text/event-stream",
): Promise<Response> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: accept };

  if (UNSAFE_METHODS.has(method)) {
    const csrf = readCookie(CSRF_COOKIE_NAME);
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  let serializedBody: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    serializedBody = JSON.stringify(options.body);
  }

  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers,
    body: serializedBody,
    signal: options.signal,
  });

  maybeNotifyUnauthorized(path, response.status);
  return response;
}

export async function apiRequest<T>(path: string, options: ApiOptions = {}): Promise<ApiResult<T>> {
  const response = await apiResponse(path, options, "application/json");
  if (response.status === 204) {
    return { ok: true, status: 204, data: undefined as T };
  }

  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }

  if (response.ok) {
    return { ok: true, status: response.status, data: parsed as T };
  }

  return {
    ok: false,
    status: response.status,
    error: (parsed as ErrorResponse | null) ?? null,
  };
}

export async function apiUploadBinary<T>(
  path: string,
  file: File | Blob,
  options: {
    method?: "PUT" | "POST";
    contentType?: string;
    signal?: AbortSignal;
  } = {},
): Promise<ApiResult<T>> {
  const method = options.method ?? "PUT";
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": options.contentType || file.type || "application/octet-stream",
  };

  if (UNSAFE_METHODS.has(method)) {
    const csrf = readCookie(CSRF_COOKIE_NAME);
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers,
    body: file,
    signal: options.signal,
  });

  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }

  if (response.ok) {
    return { ok: true, status: response.status, data: parsed as T };
  }

  maybeNotifyUnauthorized(path, response.status);

  return {
    ok: false,
    status: response.status,
    error: (parsed as ErrorResponse | null) ?? null,
  };
}
