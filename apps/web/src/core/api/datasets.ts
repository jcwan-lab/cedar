import type { DatasetPurpose, ExportFormat } from "../enums";
import type {
  DatasetFolder,
  DatasetListResponse,
  DatasetVersionListItem,
  DatasetVersionSummary,
  ExportRecordSummary,
} from "../types/datasets";
import { apiRequest, type ApiResult } from "./client";

export function fetchDatasetFolders(workspaceId: string): Promise<ApiResult<DatasetFolder[]>> {
  return apiRequest<DatasetFolder[]>(`/api/workspaces/${workspaceId}/dataset-folders`);
}

export function fetchDatasets(
  workspaceId: string,
  folderId?: string,
): Promise<ApiResult<DatasetListResponse>> {
  const qs = folderId ? `?folder_id=${encodeURIComponent(folderId)}` : "";
  return apiRequest<DatasetListResponse>(`/api/workspaces/${workspaceId}/datasets${qs}`);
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
): Promise<ApiResult<ExportRecordSummary>> {
  return apiRequest<ExportRecordSummary>(`/api/workspaces/${workspaceId}/exports`, {
    method: "POST",
    body: {
      dataset_version_id: datasetVersionId,
      recipe_name: recipeName,
      export_format: exportFormat,
    },
  });
}
