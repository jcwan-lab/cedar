from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from apps.api.db.session import get_session_factory

type ResolveUser = Callable[[Session], UUID]


@dataclass(frozen=True)
class ToolContext:
    db: Session
    user_id: UUID


@contextmanager
def tool_context(resolve_user: ResolveUser) -> Iterator[ToolContext]:
    with get_session_factory()() as db:
        yield ToolContext(db, resolve_user(db))
