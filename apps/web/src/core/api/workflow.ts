import type { ActivitySignalType, ProjectExportMode, WorkItemLifecycle } from "../enums";
import type { ProjectExportTask } from "../types/datasets";
import type {
  BatchStep,
  BatchSummary,
  ClaimNextResponse,
  DraftSnapshot,
  ImportDialoguePackagePayload,
  ImportedDialogueItem,
  ImportedPreannotationItem,
  ImportPreannotationsPayload,
  ProjectSummary,
  ReportActivityResponse,
  SourceItemInput,
  StepAttempt,
  SubmissionResult,
  UploadedStorageObject,
  WorkItemSummary,
} from "../types/workflow";
import { apiRequest, apiUploadBinary, type ApiResult } from "./client";

export interface MyTaskStepSummary {
  id: string;
  step_order: number;
  name: string;
  kind: "annotate" | "review" | "acceptance";
  allowed_role: "annotator" | "reviewer" | "project_admin";
  claim_mode?: "single" | "batch_reserve";
  max_reserved_per_user?: number;
  total_count: number;
  ready_count: number;
  in_progress_count: number;
  completed_count: number;
  returned_count: number;
  cancelled_count: number;
}

export interface MyClaimedTask {
  attempt_id: string;
  work_item_id: string;
  source_item_id: string;
  stable_sample_key: string;
  project_id: string;
  project_name: string;
  batch_id: string;
  batch_name: string;
  step_id: string;
  step_name: string;
  step_kind: "annotate" | "review" | "acceptance";
  round: number;
  claim_state: "in_progress" | "reserved";
  expires_at: string | null;
  template_name: string;
  renderer_key: string;
  annotation_schema: Record<string, unknown>;
}

export interface MyTaskBatchSummary {
  id: string;
  name: string;
  template_version_id: string;
  template_name: string;
  renderer_key: string;
  annotation_schema: Record<string, unknown>;
  total_items: number;
  steps: MyTaskStepSummary[];
}

export interface MyTaskProject {
  project_id: string;
  project_name: string;
  project_description: string;
  roles: Array<"annotator" | "reviewer">;
  batches: MyTaskBatchSummary[];
}

export interface ProjectRolesRecord {
  project_id: string;
  member_roles: Array<{ user_id: string; role: string }>;
  group_roles: Array<{ group_id: string; role: string }>;
}

export function fetchMyTaskProjects(workspaceId: string): Promise<ApiResult<MyTaskProject[]>> {
  return apiRequest<MyTaskProject[]>(`/api/workspaces/${workspaceId}/tasks/projects`);
}

export function fetchMyClaimedTasks(workspaceId: string): Promise<ApiResult<MyClaimedTask[]>> {
  return apiRequest<MyClaimedTask[]>(`/api/workspaces/${workspaceId}/tasks/claimed`);
}

export function updateProjectApi(
  workspaceId: string,
  projectId: string,
  payload: { name?: string; description?: string },
): Promise<ApiResult<ProjectSummary>> {
  return apiRequest<ProjectSummary>(`/api/workspaces/${workspaceId}/projects/${projectId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function updateBatchStepApi(
  workspaceId: string,
  batchId: string,
  stepId: string,
  payload: {
    claim_mode?: "single" | "batch_reserve";
    max_reserved_per_user?: number;
    lease_seconds?: number;
    reservation_seconds?: number;
    allow_self_review?: boolean;
  },
): Promise<ApiResult<BatchStep>> {
  return apiRequest<BatchStep>(`/api/workspaces/${workspaceId}/batches/${batchId}/steps/${stepId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function createProjectApi(
  workspaceId: string,
  payload: { name: string; description: string },
): Promise<ApiResult<ProjectSummary>> {
  return apiRequest<ProjectSummary>(`/api/workspaces/${workspaceId}/projects`, {
    method: "POST",
    body: payload,
  });
}

export function createBatchApi(
  workspaceId: string,
  projectId: string,
  payload: { name: string; template_version_id: string },
): Promise<ApiResult<BatchSummary>> {
  return apiRequest<BatchSummary>(`/api/workspaces/${workspaceId}/projects/${projectId}/batches`, {
    method: "POST",
    body: payload,
  });
}

export function configureBatchStepsApi(
  workspaceId: string,
  batchId: string,
  steps: Array<{
    name: string;
    kind: "annotate" | "review" | "acceptance";
    allowed_role: "annotator" | "reviewer" | "project_admin";
    allow_self_review?: boolean;
  }>,
): Promise<ApiResult<BatchStep[]>> {
  return apiRequest<BatchStep[]>(`/api/workspaces/${workspaceId}/batches/${batchId}/steps`, {
    method: "POST",
    body: { steps },
  });
}

export function fetchProjectRolesApi(
  workspaceId: string,
  projectId: string,
): Promise<ApiResult<ProjectRolesRecord>> {
  return apiRequest<ProjectRolesRecord>(`/api/workspaces/${workspaceId}/projects/${projectId}/roles`);
}

export function bindProjectMemberRoleApi(
  workspaceId: string,
  projectId: string,
  payload: { user_id: string; role: "annotator" | "reviewer" },
): Promise<ApiResult<ProjectRolesRecord>> {
  return apiRequest<ProjectRolesRecord>(`/api/workspaces/${workspaceId}/projects/${projectId}/roles/members`, {
    method: "POST",
    body: payload,
  });
}

export function bindProjectGroupRoleApi(
  workspaceId: string,
  projectId: string,
  payload: { group_id: string; role: "annotator" | "reviewer" },
): Promise<ApiResult<ProjectRolesRecord>> {
  return apiRequest<ProjectRolesRecord>(`/api/workspaces/${workspaceId}/projects/${projectId}/roles/groups`, {
    method: "POST",
    body: payload,
  });
}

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

export interface ProjectBatchProgress {
  batch_id: string;
  batch_name: string;
  template_version_id: string;
  template_id?: string | null;
  template_name?: string;
  template_version?: number;
  source_media_count?: number;
  source_download_url?: string | null;
  total_items: number;
  ready_count: number;
  in_progress_count: number;
  submitted_count: number;
  accepted_count: number;
  returned_count: number;
  completion_rate: number;
  steps: Array<{
    id: string;
    name: string;
    kind: string;
    step_order: number;
    claim_mode?: "single" | "batch_reserve";
    max_reserved_per_user?: number;
    lease_seconds?: number;
    reservation_seconds?: number;
    allow_self_review?: boolean;
  }>;
  created_at: string;
}

export interface ProjectOverview {
  project_id: string;
  project_name: string;
  template_id?: string | null;
  template_name?: string | null;
  template_version?: number | null;
  template_sources?: string[];
  source_media_count?: number;
  source_download_url?: string | null;
  total_batches: number;
  total_items: number;
  accepted_items: number;
  in_progress_items: number;
  returned_attempts: number;
  overall_completion_rate: number;
  batches: ProjectBatchProgress[];
}

export interface ProjectTaskDetailRow {
  attempt_id: string;
  work_item_id: string;
  source_item_id: string;
  stable_sample_key: string;
  batch_id: string;
  batch_name: string;
  step_id: string;
  step_name: string;
  step_kind: string;
  round: number;
  status: string;
  assignee_user_id: string | null;
  assignee_username: string | null;
  started_at: string | null;
  finished_at: string | null;
  return_reason: string | null;
  accepted_revision_id: string | null;
  input_payload: Record<string, unknown>;
  annotation_payload: Record<string, unknown>;
}

export interface ProjectDataWorkflowTrailEntry {
  attempt_id: string;
  step_id: string;
  step_name: string;
  step_kind: string;
  round: number;
  status: string;
  assignee_username: string | null;
  started_at: string | null;
  finished_at: string | null;
  return_reason: string | null;
  submitted_revision_id: string | null;
}

export interface ProjectDataDetailRow {
  source_item_id: string;
  stable_sample_key: string;
  batch_id: string;
  batch_name: string;
  current_status: string;
  accepted_revision_id: string | null;
  input_payload: Record<string, unknown>;
  latest_payload: Record<string, unknown>;
  trail: ProjectDataWorkflowTrailEntry[];
}

export interface ProjectDetails {
  project_id: string;
  tasks: ProjectTaskDetailRow[];
  items: ProjectDataDetailRow[];
}

export interface ProjectMemberMetricRow {
  user_id: string;
  username: string;
  batch_id: string;
  batch_name: string;
  step_id: string;
  step_name: string;
  step_kind: string;
  claimed_count: number;
  submitted_count: number;
  accepted_count: number;
  returned_count: number;
  active_seconds: number;
  avg_seconds_per_submit: number;
}

export interface ProjectMetrics {
  project_id: string;
  total_active_seconds: number;
  total_submitted: number;
  rows: ProjectMemberMetricRow[];
}

export interface CreateProjectExportTaskPayload {
  mode: ProjectExportMode;
  batch_id?: string | null;
  status: "all" | "accepted" | "completed" | "in_progress" | "returned";
  search?: string;
  format?: "jsonl" | "csv";
  include_attachments?: boolean;
  target_dataset_id?: string | null;
}

export function fetchProjectOverviewApi(workspaceId: string, projectId: string): Promise<ApiResult<ProjectOverview>> {
  return apiRequest<ProjectOverview>(`/api/workspaces/${workspaceId}/projects/${projectId}/overview`);
}

export function fetchProjectDetailsApi(
  workspaceId: string,
  projectId: string,
  filters: { search?: string; batchId?: string; stepId?: string; status?: string; userId?: string } = {},
): Promise<ApiResult<ProjectDetails>> {
  const params = new URLSearchParams();
  if (filters.search) params.set("search", filters.search);
  if (filters.batchId) params.set("batch_id", filters.batchId);
  if (filters.stepId) params.set("step_id", filters.stepId);
  if (filters.status && filters.status !== "all") params.set("status", filters.status);
  if (filters.userId) params.set("user_id", filters.userId);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return apiRequest<ProjectDetails>(`/api/workspaces/${workspaceId}/projects/${projectId}/details${qs}`);
}

export function fetchProjectMetricsApi(
  workspaceId: string,
  projectId: string,
  filters: { search?: string; batchId?: string; stepId?: string; userId?: string } = {},
): Promise<ApiResult<ProjectMetrics>> {
  const params = new URLSearchParams();
  if (filters.search) params.set("search", filters.search);
  if (filters.batchId) params.set("batch_id", filters.batchId);
  if (filters.stepId) params.set("step_id", filters.stepId);
  if (filters.userId) params.set("user_id", filters.userId);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return apiRequest<ProjectMetrics>(`/api/workspaces/${workspaceId}/projects/${projectId}/metrics${qs}`);
}

export function createProjectExportTaskApi(
  workspaceId: string,
  projectId: string,
  payload: CreateProjectExportTaskPayload,
): Promise<ApiResult<ProjectExportTask>> {
  return apiRequest<ProjectExportTask>(`/api/workspaces/${workspaceId}/projects/${projectId}/export`, {
    method: "POST",
    body: payload,
  });
}

export function fetchProjectExportTasksApi(
  workspaceId: string,
  projectId: string,
): Promise<ApiResult<ProjectExportTask[]>> {
  return apiRequest<ProjectExportTask[]>(`/api/workspaces/${workspaceId}/projects/${projectId}/exports`);
}

export function fetchProjectExportTaskDetailApi(
  workspaceId: string,
  projectId: string,
  exportId: string,
): Promise<ApiResult<ProjectExportTask>> {
  return apiRequest<ProjectExportTask>(`/api/workspaces/${workspaceId}/projects/${projectId}/exports/${exportId}`);
}

export function uploadWorkspaceObjectApi(
  workspaceId: string,
  objectKey: string,
  file: File | Blob,
): Promise<ApiResult<UploadedStorageObject>> {
  const encodedKey = objectKey
    .replace(/^\/+/, "")
    .split("/")
    .map(segment => encodeURIComponent(segment))
    .join("/");
  return apiUploadBinary<UploadedStorageObject>(
    `/api/workspaces/${workspaceId}/storage/objects/${encodedKey}`,
    file,
    { method: "PUT", contentType: file.type || "application/octet-stream" },
  );
}

export function importBatchSamplesApi(
  workspaceId: string,
  batchId: string,
  samples: SourceItemInput[],
): Promise<ApiResult<WorkItemSummary[]>> {
  return apiRequest<WorkItemSummary[]>(`/api/workspaces/${workspaceId}/batches/${batchId}/samples`, {
    method: "POST",
    body: { samples },
  });
}

export function importMappedPreannotationsApi(
  workspaceId: string,
  batchId: string,
  payload: ImportPreannotationsPayload,
): Promise<ApiResult<ImportedPreannotationItem[]>> {
  return apiRequest<ImportedPreannotationItem[]>(
    `/api/workspaces/${workspaceId}/batches/${batchId}/import-preannotations`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function importDialoguePackageApi(
  workspaceId: string,
  batchId: string,
  payload: ImportDialoguePackagePayload,
): Promise<ApiResult<ImportedDialogueItem[]>> {
  return apiRequest<ImportedDialogueItem[]>(
    `/api/workspaces/${workspaceId}/dialogue/batches/${batchId}/import-package`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function reportAttemptActivityApi(
  workspaceId: string,
  attemptId: string,
  payload: {
    lease_generation: number;
    event_seq: number;
    activity_type: ActivitySignalType;
    duration_seconds: number;
    active_audio_progress?: boolean;
  },
): Promise<ApiResult<ReportActivityResponse>> {
  return apiRequest<ReportActivityResponse>(
    `/api/workspaces/${workspaceId}/attempts/${attemptId}/activity`,
    {
      method: "POST",
      body: {
        lease_generation: payload.lease_generation,
        event_seq: payload.event_seq,
        activity_type: payload.activity_type,
        duration_seconds: payload.duration_seconds,
        active_audio_progress: payload.active_audio_progress ?? false,
      },
    },
  );
}

export function renewAttemptLeaseApi(
  workspaceId: string,
  attemptId: string,
  leaseGeneration: number,
): Promise<ApiResult<StepAttempt>> {
  return apiRequest<StepAttempt>(`/api/workspaces/${workspaceId}/attempts/${attemptId}/renew`, {
    method: "POST",
    body: { lease_generation: leaseGeneration },
  });
}

export function skipAttemptApi(
  workspaceId: string,
  attemptId: string,
  payload: {
    lease_generation: number;
    reason?: string;
    cooldown_seconds?: number;
  },
): Promise<ApiResult<StepAttempt>> {
  return apiRequest<StepAttempt>(`/api/workspaces/${workspaceId}/attempts/${attemptId}/skip`, {
    method: "POST",
    body: {
      lease_generation: payload.lease_generation,
      reason: payload.reason ?? "",
      cooldown_seconds: payload.cooldown_seconds ?? 600,
    },
  });
}

export function assignAttemptApi(
  workspaceId: string,
  attemptId: string,
  userId: string | null,
): Promise<ApiResult<StepAttempt>> {
  return apiRequest<StepAttempt>(`/api/workspaces/${workspaceId}/attempts/${attemptId}/assign`, {
    method: "POST",
    body: { user_id: userId },
  });
}

export function cancelWorkItemApi(
  workspaceId: string,
  workItemId: string,
  reason: string,
): Promise<ApiResult<{ lifecycle: WorkItemLifecycle }>> {
  return apiRequest<{ lifecycle: WorkItemLifecycle }>(
    `/api/workspaces/${workspaceId}/work-items/${workItemId}/cancel`,
    {
      method: "POST",
      body: { reason },
    },
  );
}
