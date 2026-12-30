import type { BackgroundJobStatus } from "../enums";
import type { BackgroundJob } from "../types/jobs";
import { apiRequest, type ApiResult } from "./client";

export function fetchWorkspaceJobsApi(
  workspaceId: string,
  opts: { subjectType?: string; subjectId?: string; status?: BackgroundJobStatus; limit?: number } = {},
): Promise<ApiResult<BackgroundJob[]>> {
  const params = new URLSearchParams();
  if (opts.subjectType) params.set("subject_type", opts.subjectType);
  if (opts.subjectId) params.set("subject_id", opts.subjectId);
  if (opts.status) params.set("status", opts.status);
  if (opts.limit !== undefined) params.set("limit", String(opts.limit));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return apiRequest<BackgroundJob[]>(`/api/workspaces/${workspaceId}/jobs${qs}`);
}

export function fetchWorkspaceJobDetailApi(
  workspaceId: string,
  jobId: string,
): Promise<ApiResult<BackgroundJob>> {
  return apiRequest<BackgroundJob>(`/api/workspaces/${workspaceId}/jobs/${jobId}`);
}

export function buildWorkspaceJobsWsUrl(
  workspaceId: string,
  opts: { subjectType?: string; subjectId?: string; limit?: number } = {},
): string {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const params = new URLSearchParams();
  if (opts.subjectType) params.set("subject_type", opts.subjectType);
  if (opts.subjectId) params.set("subject_id", opts.subjectId);
  if (opts.limit !== undefined) params.set("limit", String(opts.limit));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return `${proto}//${window.location.host}/api/workspaces/${workspaceId}/jobs/ws${qs}`;
}

export function withAttachmentDownload(url: string): string {
  // The entire query is signed for S3 and MinIO. Only local storage accepts this flag.
  const parsed = new URL(url, window.location.origin);
  if (parsed.origin !== window.location.origin || !parsed.pathname.startsWith("/api/storage/signed/")) return url;
  if (parsed.searchParams.has("X-Amz-Signature") || parsed.searchParams.has("download")) return url;
  return url.includes("?") ? `${url}&download=true` : `${url}?download=true`;
}
