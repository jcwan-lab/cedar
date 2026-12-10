export const CLIENT_TYPES = {
  WEB: "web",
  CLI: "cli",
} as const;

export type ClientType = (typeof CLIENT_TYPES)[keyof typeof CLIENT_TYPES];

export const MODULE_KEYS = [
  "projects",
  "templates",
  "datasets",
  "exports",
  "runners",
  "evaluations",
] as const;

export type ModuleKey = (typeof MODULE_KEYS)[number];

export const ACCESS_ERROR_CODES = {
  BOOTSTRAP_COMPLETED: "access.bootstrap_completed",
  USERNAME_TAKEN: "access.username_taken",
  RATE_LIMITED: "access.rate_limited",
  INVALID_CREDENTIALS: "access.invalid_credentials",
  UNAUTHENTICATED: "access.unauthenticated",
  SESSION_INVALID: "access.session_invalid",
  CSRF_FAILED: "access.csrf_failed",
  PLATFORM_ADMIN_REQUIRED: "access.platform_admin_required",
  WORKSPACE_ADMIN_REQUIRED: "access.workspace_admin_required",
  WORKSPACE_NOT_FOUND: "access.workspace_not_found",
  WORKSPACE_SLUG_TAKEN: "access.workspace_slug_taken",
  USER_NOT_FOUND: "access.user_not_found",
  MEMBER_NOT_FOUND: "access.member_not_found",
  LAST_PLATFORM_ADMIN: "access.last_platform_admin",
  MODULE_FORBIDDEN: "access.module_forbidden",
} as const;

export type AccessErrorCode = (typeof ACCESS_ERROR_CODES)[keyof typeof ACCESS_ERROR_CODES];
