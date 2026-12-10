from enum import StrEnum


class TemplateOwnership(StrEnum):
    SYSTEM = "system"
    USER = "user"


class TemplateVersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class TemplateRendererKey(StrEnum):
    FORM = "form"
    DIALOGUE_GRAPH = "dialogue_graph"


class TemplateErrorCode(StrEnum):
    TEMPLATE_NOT_FOUND = "templates.not_found"
    VERSION_NOT_FOUND = "templates.version_not_found"
    VERSION_IMMUTABLE = "templates.version_immutable"
    SYSTEM_TEMPLATE_READONLY = "templates.system_readonly"
    DEFINITION_INVALID = "templates.definition_invalid"
    SAMPLE_VALIDATION_FAILED = "templates.sample_validation_failed"
    VERSION_NOT_PUBLISHED = "templates.version_not_published"
    PROJECT_NOT_FOUND = "projects.not_found"
