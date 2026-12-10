import { apiRequest, type ApiResult } from "./client";
import type {
  ArgoPipelineSnapshot,
  EvaluationReport,
  EvaluationRunSummary,
  ModelSummary,
  RunnerSummary,
} from "../types/evaluation";

export function listRunners(workspaceId: string): Promise<ApiResult<RunnerSummary[]>> {
  return apiRequest<RunnerSummary[]>(`/api/workspaces/${workspaceId}/runners`);
}

export function listModels(workspaceId: string): Promise<ApiResult<ModelSummary[]>> {
  return apiRequest<ModelSummary[]>(`/api/workspaces/${workspaceId}/models`);
}

export function listEvaluationRuns(workspaceId: string): Promise<ApiResult<EvaluationRunSummary[]>> {
  return apiRequest<EvaluationRunSummary[]>(`/api/workspaces/${workspaceId}/evaluations`);
}

export function createEvaluationRun(
  workspaceId: string,
  payload: {
    dataset_version_id: string;
    model_version_id: string;
    runner_version_id: string;
    inputs: Record<string, unknown>;
  },
): Promise<ApiResult<EvaluationRunSummary>> {
  return apiRequest<EvaluationRunSummary>(`/api/workspaces/${workspaceId}/evaluations`, {
    method: "POST",
    body: payload,
  });
}

export function rerunEvaluation(workspaceId: string, runId: string): Promise<ApiResult<EvaluationRunSummary>> {
  return apiRequest<EvaluationRunSummary>(`/api/workspaces/${workspaceId}/evaluations/${runId}/rerun`, {
    method: "POST",
  });
}

export function cancelEvaluation(workspaceId: string, runId: string): Promise<ApiResult<EvaluationRunSummary>> {
  return apiRequest<EvaluationRunSummary>(`/api/workspaces/${workspaceId}/evaluations/${runId}/cancel`, {
    method: "POST",
  });
}

export function getEvaluationReport(
  workspaceId: string,
  runId: string,
  attemptId?: string,
): Promise<ApiResult<EvaluationReport>> {
  const qs = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : "";
  return apiRequest<EvaluationReport>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/report${qs}`,
  );
}

export function triggerEvaluationRun(
  workspaceId: string,
  runId: string,
): Promise<ApiResult<EvaluationRunSummary>> {
  return apiRequest<EvaluationRunSummary>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/trigger`,
    { method: "POST" },
  );
}

export function getEvaluationPipeline(
  workspaceId: string,
  runId: string,
  attemptId?: string,
): Promise<ApiResult<ArgoPipelineSnapshot>> {
  const qs = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : "";
  return apiRequest<ArgoPipelineSnapshot>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/pipeline${qs}`,
  );
}

export function buildEvaluationWsUrl(
  workspaceId: string,
  runId: string,
  options?: { attemptId?: string; autoTrigger?: boolean },
): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const params = new URLSearchParams();
  if (options?.attemptId) params.set("attempt_id", options.attemptId);
  if (options?.autoTrigger) params.set("auto_trigger", "true");
  const qs = params.toString() ? `?${params.toString()}` : "";
  return `${protocol}//${window.location.host}/api/workspaces/${workspaceId}/evaluations/${runId}/ws${qs}`;
}
