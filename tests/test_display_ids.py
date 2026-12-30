"""Stable public record numbers, separate from UUID relationships and row order."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pydantic import ValidationError
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError
from test_workflow import TEST_DATABASE_URL
from test_workflow import clean_workflow_db as clean_workflow_db

from apps.api.db.display_ids import display_number
from apps.api.db.migrations.versions import d110_display_ids
from apps.api.db.models.access import Workspace
from apps.api.db.session import get_engine, get_session_factory
from apps.api.schemas.templates import CreateProjectRequest, ProjectResponse

pytestmark = pytest.mark.skipif(
    "cedar-test." not in TEST_DATABASE_URL, reason="Requires the disposable dev/test.sh cluster"
)


def test_existing_rows_and_identity_restart() -> None:
    with get_engine(TEST_DATABASE_URL).begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            d110_display_ids.downgrade()
            conn.execute(text("""
                INSERT INTO workspaces (id, created_at, slug, name)
                VALUES (:a, '2026-01-02', 'last', 'Last'),
                       (:b, '2026-01-01', 'second', 'Second'),
                       (:c, '2026-01-01', 'first', 'First')
            """), {"a": UUID(int=1), "b": UUID(int=3), "c": UUID(int=2)})
            d110_display_ids.upgrade()
        for table in d110_display_ids.TABLES:
            assert any(
                c["column_names"] == ["display_id"]
                for c in inspect(conn).get_unique_constraints(table)
            )
        assert conn.execute(text("SELECT slug, display_id FROM workspaces ORDER BY display_id")).all() == [
            ("first", 1), ("second", 2), ("last", 3)
        ]
        conn.execute(text("DELETE FROM workspaces WHERE display_id = 3"))
        conn.execute(text("UPDATE workspaces SET name = 'Renamed' WHERE slug = 'first'"))
        assert conn.scalar(text("SELECT display_id FROM workspaces WHERE name = 'Renamed'")) == 1
        assert conn.scalar(text("""
            INSERT INTO workspaces (id, created_at, slug, name)
            VALUES (gen_random_uuid(), now(), 'fourth', 'Fourth') RETURNING display_id
        """)) == 4
        with pytest.raises(DBAPIError), conn.begin_nested():
            conn.execute(text("UPDATE workspaces SET display_id = 8 WHERE slug = 'first'"))


def test_concurrent_allocation() -> None:
    sessions = get_session_factory(TEST_DATABASE_URL)
    ready = Barrier(4, timeout=10)

    def insert(i: int) -> int:
        with sessions.begin() as db:
            row = Workspace(slug=f"workspace-{i}", name="Example")
            db.add(row)
            ready.wait()
            db.flush()
            return row.display_id

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(insert, range(4))) == [1, 2, 3, 4]


def test_number_boundaries_and_read_only_field() -> None:
    assert display_number("#12") == display_number("12") == 12
    for value in ("", "#", "#0", "-1", "01", "1.0", "##1", "9007199254740992", "1" * 100):
        assert display_number(value) is None
    with pytest.raises(ValidationError):
        CreateProjectRequest.model_validate({"name": "Project", "display_id": 10})
    valid = dict(name="Project", description="", created_at="2026-01-01T00:00:00Z", id=UUID(int=1))
    with pytest.raises(ValidationError):
        ProjectResponse.model_validate(valid)
    for invalid in (0, -1, True, "1", 2**53):
        with pytest.raises(ValidationError):
            ProjectResponse.model_validate({**valid, "display_id": invalid})
