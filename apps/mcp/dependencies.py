from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from apps.api.db.session import get_session_factory

type ResolveUser = Callable[[Session], UUID]


@dataclass(frozen=True)
class ToolContext:
    db: Session
    user_id: UUID


@contextmanager
def tool_context(resolve_user: ResolveUser, sessions: sessionmaker[Session] | None = None) -> Iterator[ToolContext]:
    factory = sessions if sessions is not None else get_session_factory()
    with factory() as db:
        yield ToolContext(db, resolve_user(db))
