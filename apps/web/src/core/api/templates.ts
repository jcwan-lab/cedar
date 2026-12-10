import type {
  CreateTemplatePayload,
  TemplateItem,
  TemplateVersion,
  ValidateSampleResponse,
} from "../types/templates";
import { apiRequest, type ApiResult } from "./client";

export function fetchWorkspaceTemplates(workspaceId: string): Promise<ApiResult<TemplateItem[]>> {
  return apiRequest<TemplateItem[]>(`/api/workspaces/${workspaceId}/templates`);
}

export function createWorkspaceTemplate(
  workspaceId: string,
  payload: CreateTemplatePayload,
): Promise<ApiResult<TemplateItem>> {
  return apiRequest<TemplateItem>(`/api/workspaces/${workspaceId}/templates`, {
    method: "POST",
    body: payload,
  });
}

export function publishWorkspaceTemplateVersion(
  workspaceId: string,
  templateId: string,
  versionId: string,
): Promise<ApiResult<TemplateVersion>> {
  return apiRequest<TemplateVersion>(
    `/api/workspaces/${workspaceId}/templates/${templateId}/versions/${versionId}/publish`,
    { method: "POST" },
  );
}

export function validateSampleOnServer(
  workspaceId: string,
  templateId: string,
  versionId: string,
  input: Record<string, unknown>,
  annotation?: Record<string, unknown>,
): Promise<ApiResult<ValidateSampleResponse>> {
  return apiRequest<ValidateSampleResponse>(
    `/api/workspaces/${workspaceId}/templates/${templateId}/versions/${versionId}/validate-sample`,
    {
      method: "POST",
      body: annotation !== undefined ? { input, annotation } : { input },
    },
  );
}
