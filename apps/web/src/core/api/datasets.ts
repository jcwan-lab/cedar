import type { DatasetPurpose, ExportFormat } from "../enums";
import type {
  DatasetFolder,
  DatasetItemDetail,
  DatasetItemPage,
  DatasetItemLineage,
  DatasetListResponse,
  DatasetSummary,
  DatasetVersionLineage,
  DatasetVersionListItem,
  DatasetVersionMembersPage,
  DatasetVersionSummary,
  ExportRecordSummary,
  MemberDiffStatus,
} from "../types/datasets";
import type { ImportedPreannotationItem, ImportPreannotationsPayload } from "../types/workflow";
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

export function moveDatasetFolderApi(
  workspaceId: string,
  folderId: string,
  newParentId: string | null,
): Promise<ApiResult<DatasetFolder>> {
  return apiRequest<DatasetFolder>(`/api/workspaces/${workspaceId}/dataset-folders/${folderId}/move`, {
    method: "POST",
    body: { new_parent_id: newParentId },
  });
}

export function moveDatasetApi(
  workspaceId: string,
  datasetId: string,
  folderId: string,
): Promise<ApiResult<DatasetSummary>> {
  return apiRequest<DatasetSummary>(`/api/workspaces/${workspaceId}/datasets/${datasetId}/move`, {
    method: "POST",
    body: { folder_id: folderId },
  });
}

export function updateDatasetApi(
  workspaceId: string,
  datasetId: string,
  payload: { name?: string; description?: string; language?: string; folder_id?: string },
): Promise<ApiResult<DatasetSummary>> {
  return apiRequest<DatasetSummary>(`/api/workspaces/${workspaceId}/datasets/${datasetId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deriveDatasetDraftApi(
  workspaceId: string,
  datasetId: string,
): Promise<ApiResult<DatasetSummary>> {
  return apiRequest<DatasetSummary>(`/api/workspaces/${workspaceId}/datasets/${datasetId}/derive-draft`, {
    method: "POST",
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

export function fetchExportRecord(workspaceId: string, exportId: string): Promise<ApiResult<ExportRecordSummary>> {
  return apiRequest<ExportRecordSummary>(`/api/workspaces/${workspaceId}/exports/${exportId}`);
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
  options?: {
    splitBatchId?: string | null;
    parentVersionId?: string | null;
    splitSeed?: number | null;
  },
): Promise<ApiResult<DatasetVersionSummary>> {
  const body: Record<string, unknown> = { purpose };
  if (options?.splitBatchId && options.splitBatchId.trim()) {
    body.split_batch_id = options.splitBatchId.trim();
  }
  if (options?.parentVersionId) {
    body.parent_version_id = options.parentVersionId;
  }
  if (options?.splitSeed !== undefined && options.splitSeed !== null) {
    body.split_seed = options.splitSeed;
  }
  return apiRequest<DatasetVersionSummary>(
    `/api/workspaces/${workspaceId}/datasets/${datasetId}/versions`,
    { method: "POST", body },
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

export function fetchDataset(workspaceId: string, datasetId: string) {
  return apiRequest<DatasetSummary>(`/api/workspaces/${workspaceId}/datasets/${datasetId}`);
}

export function fetchItemPage(workspaceId: string, datasetId: string, versionId: string | null, limit: number, offset: number) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (versionId) params.set("version_id", versionId);
  return apiRequest<DatasetItemPage>(`/api/workspaces/${workspaceId}/datasets/${datasetId}/items/page?${params}`);
}

export function fetchDatasetItem(workspaceId: string, datasetId: string, itemId: string, versionId: string | null) {
  const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : "";
  return apiRequest<DatasetItemDetail>(`/api/workspaces/${workspaceId}/datasets/${datasetId}/items/${itemId}${query}`);
}

export function fetchDatasetItems(
  workspaceId: string,
  datasetId: string,
  versionId?: string | null,
): Promise<ApiResult<DatasetItemDetail[]>> {
  const qs = versionId ? `?version_id=${encodeURIComponent(versionId)}` : "";
  return apiRequest<DatasetItemDetail[]>(`/api/workspaces/${workspaceId}/datasets/${datasetId}/items${qs}`);
}

export function reviewDatasetDraft(workspaceId: string, datasetId: string, sourceId: string,
  draftVersionId: string, approved: boolean, reason: string) {
  return apiRequest<{ approved: boolean; revision_id: string | null }>(
    `/api/workspaces/${workspaceId}/datasets/${datasetId}/items/${sourceId}/review`,
    { method: "POST", body: { draft_version_id: draftVersionId, approved, reason } },
  );
}

export function saveDatasetItemDraftApi(
  workspaceId: string,
  datasetId: string,
  sourceItemId: string,
  payload: Record<string, unknown>,
  expectedVersion: number,
  requestId: string,
  baselineRevisionId: string,
): Promise<ApiResult<{ version: number; payload: Record<string, unknown>; updated_at: string }>> {
  return apiRequest(`/api/workspaces/${workspaceId}/datasets/${datasetId}/items/${sourceItemId}/draft`, {
    method: "PUT",
    body: {
      payload,
      expected_version: expectedVersion,
      request_id: requestId,
      baseline_revision_id: baselineRevisionId,
    },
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
