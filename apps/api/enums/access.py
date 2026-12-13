from enum import StrEnum


class ModuleKey(StrEnum):
    TEMPLATES = "templates"
    PROJECTS = "projects"
    DATASETS = "datasets"
    EXPORTS = "exports"
    EVALUATIONS = "evaluations"
    RUNNERS = "runners"


class ClientType(StrEnum):
    WEB = "web"
    CLI = "cli"


class AccessErrorCode(StrEnum):
    BOOTSTRAP_COMPLETED = "access.bootstrap_completed"
    USERNAME_TAKEN = "access.username_taken"
    RATE_LIMITED = "access.rate_limited"
    INVALID_CREDENTIALS = "access.invalid_credentials"
    UNAUTHENTICATED = "access.unauthenticated"
    SESSION_INVALID = "access.session_invalid"
    CSRF_FAILED = "access.csrf_failed"
    PLATFORM_ADMIN_REQUIRED = "access.platform_admin_required"
    WORKSPACE_ADMIN_REQUIRED = "access.workspace_admin_required"
    WORKSPACE_NOT_FOUND = "access.workspace_not_found"
    WORKSPACE_SLUG_TAKEN = "access.workspace_slug_taken"
    USER_NOT_FOUND = "access.user_not_found"
    MEMBER_NOT_FOUND = "access.member_not_found"
    LAST_PLATFORM_ADMIN = "access.last_platform_admin"
    MODULE_FORBIDDEN = "access.module_forbidden"


class AuditAction(StrEnum):
    USER_BOOTSTRAP_ADMIN = "user.bootstrap_admin"
    USER_CREATE = "user.create"
    USER_ACTIVATE = "user.activate"
    USER_DEACTIVATE = "user.deactivate"
    USER_INVITE = "user.invite"
    USER_RESET_PASSWORD = "user.reset_password"
    PASSWORD_RESET_TOKEN = "user.password_reset_token"
    WORKSPACE_CREATE = "workspace.create"
    WORKSPACE_MEMBER_UPSERT = "workspace.member_upsert"
    WORKSPACE_MEMBER_REMOVE = "workspace.member_remove"
    WORKSPACE_MODULES_SET = "workspace.modules_set"


class OneTimeTokenPurpose(StrEnum):
    INVITE = "invite"
    PASSWORD_RESET = "password_reset"


class AuditTargetType(StrEnum):
    USER = "user"
    WORKSPACE = "workspace"
    WORKSPACE_MEMBER = "workspace_member"


ORDERED_MODULE_KEYS: tuple[ModuleKey, ...] = (
    ModuleKey.TEMPLATES,
    ModuleKey.PROJECTS,
    ModuleKey.DATASETS,
    ModuleKey.EXPORTS,
    ModuleKey.EVALUATIONS,
    ModuleKey.RUNNERS,
)
