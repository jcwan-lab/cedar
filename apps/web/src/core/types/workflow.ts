import type {
  ClaimMode,
  DraftModule,
  StepAttemptStatus,
  StepKind,
  WorkItemLifecycle,
} from "../enums";

export interface ProjectSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  created_at: string;
}

export interface BatchSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  project_id: string;
  name: string;
  template_id: string;
  template_version_id: string;
  template_version: number;
  schema_digest: string;
  created_at: string;
}

export interface BatchStep {
  display_id: number;
  id: string;
  batch_id: string;
  step_order: number;
  name: string;
  kind: StepKind;
  assigned_user_ids: string[];
  claim_mode: ClaimMode;
  lease_seconds: number;
  reservation_seconds: number;
  max_reserved_per_user: number;
  allow_self_review: boolean;
  assigned_group_ids: string[];
  inactivity_threshold_seconds: number;
}

export interface DraftSnapshot {
  draft_id: string;
  workspace_id: string;
  module: DraftModule;
  entity_id: string;
  baseline_ref: string;
  version: number;
  is_closed: boolean;
  payload: Record<string, unknown>;
  author_id: string | null;
  updated_at: string;
}

export interface StepAttempt {
  display_id: number;
  id: string;
  workspace_id: string;
  batch_id: string;
  work_item_id: string;
  source_item_id: string;
  stable_sample_key: string;
  step_id: string;
  step_kind: StepKind;
  round: number;
  status: StepAttemptStatus;
  designated_user_id: string | null;
  input_payload: Record<string, unknown>;
  input_revision_id: string | null;
  input_revision_payload: Record<string, unknown> | null;
  submitted_revision_id: string | null;
  return_reason: string | null;
  lease_holder_id: string | null;
  lease_generation: number;
  lease_expires_at: string | null;
  reserved_until: string | null;
  draft: DraftSnapshot | null;
}

export interface ClaimNextResponse {
  mode: ClaimMode;
  attempts: StepAttempt[];
}

export interface SubmissionResult {
  attempt: StepAttempt;
  work_item_lifecycle: WorkItemLifecycle;
  next_attempt_id: string | null;
  accepted_item_id: string | null;
}

export interface SourceItemInput {
  stable_sample_key: string;
  input_payload: Record<string, unknown>;
  priority?: number;
}

export interface WorkItemSummary {
  work_item_id: string;
  source_item_id: string;
  stable_sample_key: string;
  lifecycle: WorkItemLifecycle;
  current_attempt_id: string | null;
  current_step_id: string | null;
  current_status: StepAttemptStatus | null;
  current_round: number | null;
}

export interface UploadedStorageObject {
  bucket: string;
  storage_key: string;
  sha256: string;
  size: number;
  content_type: string;
  download_url: string;
  expires_at: string;
}

export interface ImportPreannotationsPayload {
  file_format: "jsonl" | "csv";
  content: string;
  sample_key_field: string;
  input_mapping: Record<string, unknown>;
  annotation_mapping: Record<string, unknown>;
  media_assets?: Record<string, Record<string, unknown>>;
  preview_only?: boolean;
}

export interface ImportedPreannotationItem {
  stable_sample_key: string;
  input_payload: Record<string, unknown>;
  annotation_payload: Record<string, unknown> | null;
  work_item_id: string | null;
  baseline_revision_id: string | null;
}

export interface ImportDialoguePackagePayload {
  mode: "full_package" | "openai_jsonl";
  content: string;
}

export interface ImportedDialogueItem {
  sample_key: string;
  work_item_id: string;
  source_item_id: string;
  baseline_revision_id: string;
  canonical_digest: string;
}

export interface ReportActivityResponse {
  recorded: boolean;
  counted_seconds: number;
  lease_renewed: boolean;
  lease_expires_at: string | null;
  needs_reading_confirm: boolean;
}
