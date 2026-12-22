from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import HTTPConnection

from apps.api.core.settings import get_settings


@lru_cache(maxsize=4)
def get_engine(database_url: str, echo: bool = False, pool_pre_ping: bool = True) -> Engine:
    return create_engine(database_url, echo=echo, pool_pre_ping=pool_pre_ping)


def sessions_for(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Standalone commands and workers resolve their configuration before the cache lookup."""
    cfg = get_settings().database
    return sessions_for(get_engine(database_url or cfg.url, cfg.echo, cfg.pool_pre_ping))


def app_sessions(connection: HTTPConnection) -> sessionmaker[Session]:
    return connection.app.state.sessions


def get_db(connection: HTTPConnection) -> Generator[Session, None, None]:
    with app_sessions(connection)() as session:
        yield session
