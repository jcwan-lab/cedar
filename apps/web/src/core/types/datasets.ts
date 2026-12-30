import type { DatasetPurpose, ExportFormat, ExportStatus, ProjectExportMode } from "../enums";

export interface DatasetFolder {
  display_id: number;
  id: string;
  workspace_id: string;
  parent_id: string | null;
  name: string;
  description: string;
  template_id: string | null;
  member_user_ids: string[];
  auto_granted_ancestor_ids: string[];
}

export interface DatasetSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  folder_id: string;
  template_id: string;
  name: string;
  description: string;
  language: string;
  member_count: number;
  has_draft: boolean;
  created_at: string;
}

export interface DatasetItemPage {
  items: { source_item_id: string; stable_sample_key: string; draft_version: number }[];
  total: number;
}

export interface DatasetItemDetail {
  display_id: number;
  review: {
    draft_version_id: string;
    can_review: boolean;
    return_reason: string | null;
    accepted_payload: Record<string, unknown>;
  } | null;
  template_version_id: string;
  source_item_id: string;
  stable_sample_key: string;
  accepted_revision_id: string;
  status: "draft" | "published";
  published_version_label: string | null;
  input_payload: Record<string, unknown>;
  annotation_payload: Record<string, unknown>;
  draft_version: number;
  draft_updated_at: string | null;
}

export interface DatasetListResponse {
  total: number;
  items: DatasetSummary[];
}

export interface DatasetVersionListItem {
  display_id: number;
  id: string;
  dataset_id: string;
  dataset_name: string;
  version_number: number;
  version_label: string;
  purpose: DatasetPurpose;
  template_id: string;
  manifest_digest: string;
  member_count: number;
  created_at: string;
}

export interface DatasetVersionSummary {
  display_id: number;
  id: string;
  workspace_id: string;
  dataset_id: string;
  version_number: number;
  purpose: DatasetPurpose;
  parent_version_id: string | null;
  split_batch_id: string | null;
  template_id: string;
  manifest_digest: string;
  rule_version: string;
  member_count: number;
  created_at: string;
}

export interface ExportRecordSummary {
  display_id: number;
  id: string;
  dataset_version_id: string;
  requested_by: string | null;
  requested_by_username: string | null;
  recipe_name: string;
  export_format: ExportFormat;
  include_attachments: boolean;
  attachment_count: number;
  status: ExportStatus;
  artifact_digest: string | null;
  manifest_digest: string;
  error_message: string | null;
  job_id: string | null;
  progress_percent: number;
  download_url: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface ProjectExportTask {
  display_id: number;
  id: string;
  workspace_id: string;
  project_id: string;
  mode: ProjectExportMode;
  status: ExportStatus;
  batch_id: string | null;
  batch_name: string | null;
  status_filter: string;
  search_query: string | null;
  export_format: string | null;
  include_attachments: boolean;
  attachment_count: number;
  target_dataset_id: string | null;
  target_dataset_name: string | null;
  filename: string | null;
  row_count: number;
  artifact_digest: string | null;
  download_url: string | null;
  download_expires_at: string | null;
  error_message: string | null;
  job_id: string | null;
  progress_percent: number;
  created_by: string | null;
  created_by_username: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface LineageVersionNode {
  version_id: string;
  version_number: number;
  version_label: string;
  purpose: DatasetPurpose;
  parent_version_id: string | null;
  split_batch_id: string | null;
  manifest_digest: string;
  member_count: number;
  is_current: boolean;
  created_at: string;
}

export interface LineageUpstreamSample {
  stable_sample_key: string;
  project_id: string;
  project_name: string;
  batch_id: string;
  batch_name: string;
  source_item_id: string;
  accepted_revision_id: string;
  revision_chain: string[];
  sample_digest: string;
}

export interface LineageDownstreamExport {
  id: string;
  recipe_name: string;
  export_format: ExportFormat;
  status: ExportStatus;
  artifact_digest: string | null;
  download_url: string | null;
  created_at: string;
}

export interface LineageDownstreamEvaluation {
  run_id: string;
  status: string;
  model_label: string;
  runner_label: string;
  argo_workflow_name: string | null;
  metrics: Array<{ name?: string; value?: number; unit?: string }>;
  created_at: string;
}

export interface DatasetVersionLineage {
  version_id: string;
  dataset_id: string;
  dataset_name: string;
  folder_path: string;
  version_label: string;
  purpose: DatasetPurpose;
  manifest_digest: string;
  split_batch_id: string | null;
  parent_version_id: string | null;
  derivation_chain: LineageVersionNode[];
  upstream_sources: LineageUpstreamSample[];
  downstream_exports: LineageDownstreamExport[];
  downstream_evaluations: LineageDownstreamEvaluation[];
}

export type MemberDiffStatus = "added" | "modified" | "unchanged";

export interface VersionMemberDiffItem {
  display_id: number;
  membership_display_id: number;
  membership_id: string;
  source_item_id: string;
  stable_sample_key: string;
  accepted_revision_id: string;
  sample_digest: string;
  input_artifact_digest: string;
  diff_status: MemberDiffStatus;
  base_sample_digest: string | null;
  created_at: string;
}

export interface DatasetVersionMembersPage {
  version_id: string;
  dataset_id: string;
  dataset_name: string;
  version_number: number;
  version_label: string;
  purpose: DatasetPurpose;
  manifest_digest: string;
  base_version_id: string | null;
  base_version_label: string | null;
  created_at: string;
  counts: {
    all: number;
    unchanged: number;
    modified: number;
    added: number;
  };
  total: number;
  items: VersionMemberDiffItem[];
}

export interface ItemMembershipHistoryEntry {
  membership_display_id: number;
  version_id: string;
  version_number: number;
  version_label: string;
  purpose: DatasetPurpose;
  membership_id: string;
  accepted_revision_id: string;
  sample_digest: string;
  input_artifact_digest: string;
  diff_status: MemberDiffStatus;
  annotation_payload: Record<string, unknown>;
  created_at: string;
}

export interface ItemDatasetUsageEntry {
  dataset_id: string;
  dataset_name: string;
  version_labels: string[];
}

export interface ItemProjectSourceEntry {
  project_id: string;
  project_name: string;
  batch_id: string;
  batch_name: string;
  revision_id: string;
  revision_chain: string[];
}

export interface DatasetItemLineage {
  dataset_id: string;
  dataset_name: string;
  source_item_id: string;
  stable_sample_key: string;
  input_payload: Record<string, unknown>;
  memberships: ItemMembershipHistoryEntry[];
  dataset_usages: ItemDatasetUsageEntry[];
  project_sources: ItemProjectSourceEntry[];
}
