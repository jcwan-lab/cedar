from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.core.errors import AccessError
from apps.api.enums.access import AccessErrorCode, ModuleKey
from apps.api.services.access import assert_workspace_module_access


def has_module(db: Session, user_id: UUID, workspace_id: UUID, module: ModuleKey) -> bool:
    try:
        assert_workspace_module_access(db, user_id, workspace_id, module)
    except AccessError as exc:
        if exc.code != AccessErrorCode.MODULE_FORBIDDEN:
            raise
        return False
    return True
