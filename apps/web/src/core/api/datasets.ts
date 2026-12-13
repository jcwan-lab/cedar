import type { DatasetPurpose, ExportFormat } from "../enums";
import type {
  DatasetFolder,
  DatasetItemLineage,
  DatasetListResponse,
  DatasetVersionLineage,
  DatasetVersionListItem,
  DatasetVersionMembersPage,
  DatasetVersionSummary,
  ExportRecordSummary,
  MemberDiffStatus,
} from "../types/datasets";
import { apiRequest, type ApiResult } from "./client";

export function fetchDatasetFolders(workspaceId: string): Promise<ApiResult<DatasetFolder[]>> {
  return apiRequest<DatasetFolder[]>(`/api/workspaces/${workspaceId}/dataset-folders`);
}

export function createDatasetFolder(
  workspaceId: string,
  payload: { name: string; parent_id: string | null; description?: string; template_id?: string | null },
): Promise<ApiResult<DatasetFolder>> {
  return apiRequest<DatasetFolder>(`/api/workspaces/${workspaceId}/dataset-folders`, {
    method: "POST",
    body: payload,
  });
}

export function updateDatasetFolderApi(
  workspaceId: string,
  folderId: string,
  payload: { name?: string; description?: string; template_id?: string | null; clear_template?: boolean },
): Promise<ApiResult<DatasetFolder>> {
  return apiRequest<DatasetFolder>(`/api/workspaces/${workspaceId}/dataset-folders/${folderId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function grantFolderMemberApi(
  workspaceId: string,
  folderId: string,
  userId: string,
): Promise<ApiResult<DatasetFolder>> {
  return apiRequest<DatasetFolder>(`/api/workspaces/${workspaceId}/dataset-folders/${folderId}/members`, {
    method: "POST",
    body: { user_id: userId },
  });
}

export function revokeFolderMemberApi(
  workspaceId: string,
  folderId: string,
  userId: string,
): Promise<ApiResult<DatasetFolder>> {
  return apiRequest<DatasetFolder>(
    `/api/workspaces/${workspaceId}/dataset-folders/${folderId}/members/${userId}`,
    { method: "DELETE" },
  );
}

export function createDatasetApi(
  workspaceId: string,
  payload: { folder_id: string; template_id?: string | null; name: string; description: string; language: string },
): Promise<ApiResult<DatasetListResponse["items"][number]>> {
  return apiRequest(`/api/workspaces/${workspaceId}/datasets`, {
    method: "POST",
    body: payload,
  });
}

export function fetchExportRecords(workspaceId: string): Promise<ApiResult<ExportRecordSummary[]>> {
  return apiRequest<ExportRecordSummary[]>(`/api/workspaces/${workspaceId}/exports`);
}

export function fetchDatasets(
  workspaceId: string,
  folderId?: string,
  limit = 50,
  offset = 0,
): Promise<ApiResult<DatasetListResponse>> {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (folderId) params.set("folder_id", folderId);
  return apiRequest<DatasetListResponse>(`/api/workspaces/${workspaceId}/datasets?${params.toString()}`);
}

export function fetchDatasetVersions(
  workspaceId: string,
  purpose?: DatasetPurpose,
): Promise<ApiResult<DatasetVersionListItem[]>> {
  const qs = purpose ? `?purpose=${encodeURIComponent(purpose)}` : "";
  return apiRequest<DatasetVersionListItem[]>(
    `/api/workspaces/${workspaceId}/datasets/versions${qs}`,
  );
}

export function publishDatasetVersionApi(
  workspaceId: string,
  datasetId: string,
  purpose: DatasetPurpose,
): Promise<ApiResult<DatasetVersionSummary>> {
  return apiRequest<DatasetVersionSummary>(
    `/api/workspaces/${workspaceId}/datasets/${datasetId}/versions`,
    { method: "POST", body: { purpose } },
  );
}

export function createExportApi(
  workspaceId: string,
  datasetVersionId: string,
  recipeName: string,
  exportFormat: ExportFormat,
  fieldMapping: Record<string, unknown> = {},
  includeAttachments = true,
): Promise<ApiResult<ExportRecordSummary>> {
  return apiRequest<ExportRecordSummary>(`/api/workspaces/${workspaceId}/exports`, {
    method: "POST",
    body: {
      dataset_version_id: datasetVersionId,
      recipe_name: recipeName,
      export_format: exportFormat,
      include_attachments: includeAttachments,
      field_mapping: fieldMapping,
    },
  });
}

export function fetchDatasetVersionLineage(
  workspaceId: string,
  versionId: string,
): Promise<ApiResult<DatasetVersionLineage>> {
  return apiRequest<DatasetVersionLineage>(
    `/api/workspaces/${workspaceId}/datasets/versions/${versionId}/lineage`,
  );
}

export function fetchDatasetVersionMembers(
  workspaceId: string,
  versionId: string,
  opts: { search?: string; diffStatus?: MemberDiffStatus; limit?: number; offset?: number } = {},
): Promise<ApiResult<DatasetVersionMembersPage>> {
  const params = new URLSearchParams();
  if (opts.search) params.set("search", opts.search);
  if (opts.diffStatus) params.set("diff_status", opts.diffStatus);
  if (opts.limit !== undefined) params.set("limit", String(opts.limit));
  if (opts.offset !== undefined) params.set("offset", String(opts.offset));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return apiRequest<DatasetVersionMembersPage>(
    `/api/workspaces/${workspaceId}/datasets/versions/${versionId}/members${qs}`,
  );
}

export function fetchDatasetItemLineage(
  workspaceId: string,
  datasetId: string,
  sourceItemId: string,
): Promise<ApiResult<DatasetItemLineage>> {
  return apiRequest<DatasetItemLineage>(
    `/api/workspaces/${workspaceId}/datasets/${datasetId}/items/${sourceItemId}/lineage`,
  );
}

export function regressRevisionsToDatasetApi(
  workspaceId: string,
  datasetId: string,
  acceptedRevisionIds: string[],
  idempotencyKey: string,
): Promise<ApiResult<Array<{ dataset_id: string; source_item_id: string; accepted_revision_id: string }>>> {
  return apiRequest(`/api/workspaces/${workspaceId}/datasets/${datasetId}/regress`, {
    method: "POST",
    body: {
      accepted_revision_ids: acceptedRevisionIds,
      idempotency_key: idempotencyKey,
    },
  });
}
