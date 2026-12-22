import type { GrantList, ConsentDetails, ConsentSubmission, ConsentResult } from "../types/oauth";
import { apiRequest } from "./client";

export function fetchConsent(path: string, signal: AbortSignal) {
  return apiRequest<ConsentDetails>(path + "/details", { signal });
}

export function submitConsent(path: string, body: ConsentSubmission) {
  return apiRequest<ConsentResult>(path + "/decision", { method: "POST", body });
}

export function fetchGrants(offset: number, signal: AbortSignal) {
  return apiRequest<GrantList>(`/oauth/grants/list?offset=${offset}`, { signal });
}

export function revokeGrant(id: string) {
  return apiRequest<void>(`/oauth/grants/${encodeURIComponent(id)}`, { method: "DELETE" });
}
