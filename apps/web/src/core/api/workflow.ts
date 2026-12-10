import type {
  BatchStep,
  BatchSummary,
  ClaimNextResponse,
  DraftSnapshot,
  ProjectSummary,
  StepAttempt,
  SubmissionResult,
} from "../types/workflow";
import { apiRequest, type ApiResult } from "./client";

export function fetchWorkspaceProjects(workspaceId: string): Promise<ApiResult<ProjectSummary[]>> {
  return apiRequest<ProjectSummary[]>(`/api/workspaces/${workspaceId}/projects`);
}

export function fetchProjectBatches(
  workspaceId: string,
  projectId: string,
): Promise<ApiResult<BatchSummary[]>> {
  return apiRequest<BatchSummary[]>(
    `/api/workspaces/${workspaceId}/projects/${projectId}/batches`,
  );
}

export function fetchBatchSteps(
  workspaceId: string,
  batchId: string,
): Promise<ApiResult<BatchStep[]>> {
  return apiRequest<BatchStep[]>(`/api/workspaces/${workspaceId}/batches/${batchId}/steps`);
}

export function claimNextAttempt(
  workspaceId: string,
  batchId: string,
  stepId: string,
  idempotencyKey: string,
  count = 1,
): Promise<ApiResult<ClaimNextResponse | undefined>> {
  return apiRequest<ClaimNextResponse | undefined>(
    `/api/workspaces/${workspaceId}/batches/${batchId}/claims/next`,
    {
      method: "POST",
      body: { step_id: stepId, idempotency_key: idempotencyKey, count },
    },
  );
}

export function openReserved(
  workspaceId: string,
  batchId: string,
  attemptId: string,
): Promise<ApiResult<StepAttempt>> {
  return apiRequest<StepAttempt>(
    `/api/workspaces/${workspaceId}/batches/${batchId}/claims/open-reserved`,
    { method: "POST", body: { attempt_id: attemptId } },
  );
}

export function releaseRemainingClaims(
  workspaceId: string,
  batchId: string,
  stepId: string,
): Promise<ApiResult<{ released: number }>> {
  return apiRequest<{ released: number }>(
    `/api/workspaces/${workspaceId}/batches/${batchId}/claims/release-remaining`,
    { method: "POST", body: { step_id: stepId } },
  );
}

export function saveAttemptDraftApi(
  workspaceId: string,
  attemptId: string,
  payload: Record<string, unknown>,
  expectedVersion: number,
  leaseGeneration: number,
  requestId: string,
): Promise<ApiResult<DraftSnapshot>> {
  return apiRequest<DraftSnapshot>(`/api/workspaces/${workspaceId}/attempts/${attemptId}/draft`, {
    method: "PUT",
    body: {
      payload,
      expected_version: expectedVersion,
      lease_generation: leaseGeneration,
      request_id: requestId,
    },
  });
}

export function submitAnnotationApi(
  workspaceId: string,
  attemptId: string,
  payload: Record<string, unknown>,
  leaseGeneration: number,
  expectedDraftVersion: number | null,
  idempotencyKey: string,
): Promise<ApiResult<SubmissionResult>> {
  return apiRequest<SubmissionResult>(
    `/api/workspaces/${workspaceId}/attempts/${attemptId}/submit`,
    {
      method: "POST",
      body: {
        payload,
        lease_generation: leaseGeneration,
        expected_draft_version: expectedDraftVersion,
        idempotency_key: idempotencyKey,
      },
    },
  );
}

export function submitReviewApi(
  workspaceId: string,
  attemptId: string,
  approved: boolean,
  leaseGeneration: number,
  idempotencyKey: string,
  returnReason?: string,
): Promise<ApiResult<SubmissionResult>> {
  return apiRequest<SubmissionResult>(
    `/api/workspaces/${workspaceId}/attempts/${attemptId}/review`,
    {
      method: "POST",
      body: {
        approved,
        lease_generation: leaseGeneration,
        return_reason: returnReason,
        idempotency_key: idempotencyKey,
      },
    },
  );
}
