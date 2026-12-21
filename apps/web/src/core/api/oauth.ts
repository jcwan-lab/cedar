import type { ConsentDetails, ConsentSubmission, ConsentResult } from "../types/oauth";
import { apiRequest } from "./client";

export function fetchConsent(path: string, signal: AbortSignal) {
  return apiRequest<ConsentDetails>(path + "/details", { signal });
}

export function submitConsent(path: string, body: ConsentSubmission) {
  return apiRequest<ConsentResult>(path + "/decision", { method: "POST", body });
}
