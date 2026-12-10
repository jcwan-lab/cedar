export const TEMPLATE_OWNERSHIPS = {
  SYSTEM: "system",
  USER: "user",
} as const;

export type TemplateOwnership = (typeof TEMPLATE_OWNERSHIPS)[keyof typeof TEMPLATE_OWNERSHIPS];

export const TEMPLATE_VERSION_STATUSES = {
  DRAFT: "draft",
  PUBLISHED: "published",
} as const;

export type TemplateVersionStatus =
  (typeof TEMPLATE_VERSION_STATUSES)[keyof typeof TEMPLATE_VERSION_STATUSES];

export const TEMPLATE_RENDERER_KEYS = {
  FORM: "form",
  DIALOGUE_GRAPH: "dialogue_graph",
} as const;

export type TemplateRendererKey =
  (typeof TEMPLATE_RENDERER_KEYS)[keyof typeof TEMPLATE_RENDERER_KEYS];

export const TEMPLATE_ERROR_CODES = {
  TEMPLATE_NOT_FOUND: "templates.not_found",
  VERSION_NOT_FOUND: "templates.version_not_found",
  VERSION_IMMUTABLE: "templates.version_immutable",
  SYSTEM_TEMPLATE_READONLY: "templates.system_readonly",
  DEFINITION_INVALID: "templates.definition_invalid",
  SAMPLE_VALIDATION_FAILED: "templates.sample_validation_failed",
  VERSION_NOT_PUBLISHED: "templates.version_not_published",
  PROJECT_NOT_FOUND: "projects.not_found",
} as const;

export type TemplateErrorCode =
  (typeof TEMPLATE_ERROR_CODES)[keyof typeof TEMPLATE_ERROR_CODES];
