import type { TemplateRendererKey } from "../enums";
import type {
  CreateTemplatePayload,
  TemplateItem,
  TemplateVersion,
  ValidateSampleResponse,
} from "../types/templates";
import { apiRequest, type ApiResult } from "./client";

export interface CreateTemplateVersionPayload {
  renderer_key?: TemplateRendererKey;
  input_schema: Record<string, unknown>;
  annotation_schema: Record<string, unknown>;
  ui_schema: Record<string, unknown>;
}

export interface UpdateTemplateVersionPayload {
  input_schema: Record<string, unknown>;
  annotation_schema: Record<string, unknown>;
  ui_schema: Record<string, unknown>;
}

export function fetchWorkspaceTemplates(workspaceId: string): Promise<ApiResult<TemplateItem[]>> {
  return apiRequest<TemplateItem[]>(`/api/workspaces/${workspaceId}/templates`);
}

export function fetchTemplate(workspaceId: string, templateId: string): Promise<ApiResult<TemplateItem>> {
  return apiRequest<TemplateItem>(`/api/workspaces/${workspaceId}/templates/${templateId}`);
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

export function createTemplateVersionApi(
  workspaceId: string,
  templateId: string,
  payload: CreateTemplateVersionPayload,
): Promise<ApiResult<TemplateVersion>> {
  return apiRequest<TemplateVersion>(
    `/api/workspaces/${workspaceId}/templates/${templateId}/versions`,
    {
      method: "POST",
      body: payload,
    },
  );
}

export function updateTemplateVersionApi(
  workspaceId: string,
  templateId: string,
  versionId: string,
  payload: UpdateTemplateVersionPayload,
): Promise<ApiResult<TemplateVersion>> {
  return apiRequest<TemplateVersion>(
    `/api/workspaces/${workspaceId}/templates/${templateId}/versions/${versionId}`,
    {
      method: "PUT",
      body: payload,
    },
  );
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
