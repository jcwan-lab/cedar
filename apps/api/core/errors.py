from typing import Any

from apps.api.enums.access import AccessErrorCode
from apps.api.enums.datasets import DatasetErrorCode
from apps.api.enums.evaluation import EvaluationErrorCode
from apps.api.enums.jobs import JobErrorCode
from apps.api.enums.templates import TemplateErrorCode
from apps.api.enums.workflow import WorkflowErrorCode


class CedarError(Exception):
    """Base domain error mapped to structured HTTP error responses."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


class AccessError(CedarError):
    def __init__(self, status_code: int, code: AccessErrorCode, message: str) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message)


class TemplateError(CedarError):
    def __init__(
        self,
        status_code: int,
        code: TemplateErrorCode,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message, details=details)


class JobError(CedarError):
    def __init__(self, status_code: int, code: JobErrorCode, message: str) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message)


class WorkflowError(CedarError):
    def __init__(
        self,
        status_code: int,
        code: WorkflowErrorCode,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message, details=details)


class DatasetError(CedarError):
    def __init__(
        self,
        status_code: int,
        code: DatasetErrorCode,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message, details=details)


class EvaluationError(CedarError):
    def __init__(
        self,
        status_code: int,
        code: EvaluationErrorCode,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, code=code.value, message=message, details=details)
