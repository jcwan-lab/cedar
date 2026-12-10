import type { DatasetPurpose, ExportFormat, ExportStatus } from "../enums";

export interface DatasetFolder {
  id: string;
  workspace_id: string;
  parent_id: string | null;
  name: string;
  member_user_ids: string[];
  auto_granted_ancestor_ids: string[];
}

export interface DatasetSummary {
  id: string;
  workspace_id: string;
  folder_id: string;
  template_id: string;
  name: string;
  description: string;
  member_count: number;
  created_at: string;
}

export interface DatasetListResponse {
  total: number;
  items: DatasetSummary[];
}

export interface DatasetVersionListItem {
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
  id: string;
  dataset_version_id: string;
  recipe_name: string;
  export_format: ExportFormat;
  status: ExportStatus;
  artifact_digest: string | null;
  manifest_digest: string;
  download_url: string | null;
}
