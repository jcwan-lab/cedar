import { apiRequest, type ApiResult } from "./client";
import type {
  ArgoNodeLogs,
  ArgoPipelineSnapshot,
  ArgoWorkflowYaml,
  EvaluationCompareResult,
  EvaluationReport,
  EvaluationRunSummary,
  ModelSummary,
  RunnerSummary,
} from "../types/evaluation";

export function listRunners(workspaceId: string): Promise<ApiResult<RunnerSummary[]>> {
  return apiRequest<RunnerSummary[]>(`/api/workspaces/${workspaceId}/runners`);
}

export function createRunnerApi(
  workspaceId: string,
  payload: { name: string; description: string },
): Promise<ApiResult<RunnerSummary>> {
  return apiRequest<RunnerSummary>(`/api/workspaces/${workspaceId}/runners`, {
    method: "POST",
    body: payload,
  });
}

export function updateRunnerApi(
  workspaceId: string,
  runnerId: string,
  payload: { name: string; description: string },
): Promise<ApiResult<RunnerSummary>> {
  return apiRequest<RunnerSummary>(`/api/workspaces/${workspaceId}/runners/${runnerId}`, {
    method: "PUT",
    body: payload,
  });
}

export function createRunnerVersionApi(
  workspaceId: string,
  runnerId: string,
  payload: {
    template_id: string;
    bound_model_id?: string | null;
    compatible_template_versions?: number[];
    namespace?: string;
    workflow_template_name: string;
    workflow_template_spec: Record<string, unknown>;
    dependency_digests?: Record<string, string>;
    resource_preset?: Record<string, unknown>;
    input_schema?: Record<string, unknown>;
    output_schema?: Record<string, unknown>;
  },
): Promise<ApiResult<RunnerSummary["versions"][number]>> {
  return apiRequest(`/api/workspaces/${workspaceId}/runners/${runnerId}/versions`, {
    method: "POST",
    body: payload,
  });
}

export function updateRunnerVersionApi(
  workspaceId: string,
  runnerId: string,
  versionId: string,
  payload: {
    template_id: string;
    bound_model_id?: string | null;
    compatible_template_versions?: number[];
    namespace?: string;
    workflow_template_name: string;
    workflow_template_spec: Record<string, unknown>;
    dependency_digests?: Record<string, string>;
    resource_preset?: Record<string, unknown>;
    input_schema?: Record<string, unknown>;
    output_schema?: Record<string, unknown>;
  },
): Promise<ApiResult<RunnerSummary["versions"][number]>> {
  return apiRequest(`/api/workspaces/${workspaceId}/runners/${runnerId}/versions/${versionId}`, {
    method: "PUT",
    body: payload,
  });
}

export function publishRunnerVersionApi(
  workspaceId: string,
  runnerId: string,
  versionId: string,
): Promise<ApiResult<RunnerSummary["versions"][number]>> {
  return apiRequest(`/api/workspaces/${workspaceId}/runners/${runnerId}/versions/${versionId}/publish`, {
    method: "POST",
  });
}

export function listModels(workspaceId: string): Promise<ApiResult<ModelSummary[]>> {
  return apiRequest<ModelSummary[]>(`/api/workspaces/${workspaceId}/models`);
}

export function createModelApi(
  workspaceId: string,
  payload: { name: string; description: string },
): Promise<ApiResult<ModelSummary>> {
  return apiRequest<ModelSummary>(`/api/workspaces/${workspaceId}/models`, {
    method: "POST",
    body: payload,
  });
}

export function createModelVersionApi(
  workspaceId: string,
  modelId: string,
  payload: {
    version_label: string;
    source_type: string;
    image_digest?: string | null;
    endpoint_url?: string | null;
    endpoint_version?: string | null;
    reproducibility_note?: string;
  },
): Promise<ApiResult<ModelSummary["versions"][number]>> {
  return apiRequest(`/api/workspaces/${workspaceId}/models/${modelId}/versions`, {
    method: "POST",
    body: payload,
  });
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

export function compareEvaluationRunsApi(
  workspaceId: string,
  leftRunId: string,
  rightRunId: string,
): Promise<ApiResult<EvaluationCompareResult>> {
  const params = new URLSearchParams({
    left_run_id: leftRunId,
    right_run_id: rightRunId,
  });
  return apiRequest<EvaluationCompareResult>(
    `/api/workspaces/${workspaceId}/evaluations/compare?${params.toString()}`,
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

export function getEvaluationWorkflowYaml(
  workspaceId: string,
  runId: string,
  attemptId?: string,
): Promise<ApiResult<ArgoWorkflowYaml>> {
  const qs = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : "";
  return apiRequest<ArgoWorkflowYaml>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/yaml${qs}`,
  );
}

export function getEvaluationNodeLogs(
  workspaceId: string,
  runId: string,
  nodeName: string,
  attemptId?: string,
): Promise<ApiResult<ArgoNodeLogs>> {
  const qs = attemptId ? `?attempt_id=${encodeURIComponent(attemptId)}` : "";
  return apiRequest<ArgoNodeLogs>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/nodes/${encodeURIComponent(nodeName)}/logs${qs}`,
  );
}

export function retryEvaluationNodeApi(
  workspaceId: string,
  runId: string,
  nodeName: string,
  payload: {
    restart_successful: boolean;
    node_field_selector?: string;
    parameters: Record<string, unknown>;
  },
): Promise<ApiResult<ArgoPipelineSnapshot>> {
  return apiRequest<ArgoPipelineSnapshot>(
    `/api/workspaces/${workspaceId}/evaluations/${runId}/nodes/${encodeURIComponent(nodeName)}/retry`,
    { method: "POST", body: payload },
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
