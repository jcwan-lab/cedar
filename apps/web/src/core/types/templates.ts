import type {
  TemplateOwnership,
  TemplateRendererKey,
  TemplateVersionStatus,
} from "../enums";

export interface ValidationIssue {
  path: string;
  code: string;
  message: string;
}

export interface TemplateVersion {
  display_id: number;
  id: string;
  template_id: string;
  version: number;
  status: TemplateVersionStatus;
  renderer_key: TemplateRendererKey;
  input_schema: Record<string, unknown>;
  annotation_schema: Record<string, unknown>;
  ui_schema: Record<string, unknown>;
  schema_digest: string;
  component_registry_version: string;
  published_at: string | null;
  created_at: string;
}

export interface TemplateItem {
  display_id: number;
  id: string;
  data_type: string;
  workspace_id: string | null;
  ownership: TemplateOwnership;
  name: string;
  description: string;
  versions: TemplateVersion[];
}

export interface CreateTemplatePayload {
  name: string;
  description?: string;
  renderer_key?: TemplateRendererKey;
  input_schema: Record<string, unknown>;
  annotation_schema: Record<string, unknown>;
  ui_schema: Record<string, unknown>;
}

export interface ValidateSampleResponse {
  valid: boolean;
  issues: ValidationIssue[];
}
