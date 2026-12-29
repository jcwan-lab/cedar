from enum import StrEnum


class Destination(StrEnum):
    TASKS = "tasks"
    PROJECTS = "projects"
    TEMPLATES = "templates"
    DATASETS = "datasets"
    EXPORTS = "exports"
    RUNNERS = "runners"
    EVALUATIONS = "evaluations"
    JOBS = "jobs"
    ACL = "acl"


class RunState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


class Preference(StrEnum):
    NOTE = "note"
    LANGUAGE = "language"
    FORMAT = "format"
    METRIC = "metric"
    DOMAIN = "domain"
    NAVIGATION = "navigation"


class Feedback(StrEnum):
    HELPFUL = "helpful"
    UNHELPFUL = "unhelpful"
    WRONG_TARGET = "wrong_target"


class Target(StrEnum):
    """Source selected by the internal planner, never an object identifier."""

    PAGE = "page"
    PREVIOUS = "previous"
    LIST = "list"
    ALL = "all"
    UNRESOLVED = "unresolved"
