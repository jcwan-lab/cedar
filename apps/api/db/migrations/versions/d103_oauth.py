"""Add CEDAR OAuth authorization records

Revision ID: d103_oauth
Revises: d102_workflow_tasks
Create Date: 2026-12-21 17:10:29.513637
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d103_oauth"
down_revision: str | Sequence[str] | None = "d102_workflow_tasks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "oauth_clients",
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("redirect_uris", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("allowed_scope", sa.String(length=64), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("allowed_scope = 'cedar.read'", name="ck_oauth_client_scope"),
        sa.CheckConstraint("btrim(client_id) <> '' AND btrim(name) <> ''", name="ck_oauth_client_identity"),
        sa.CheckConstraint("secret_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_client_secret"),
        sa.CheckConstraint(
            "cardinality(redirect_uris) > 0 AND array_ndims(redirect_uris) = 1 AND array_position(redirect_uris, NULL) IS NULL AND NOT ('' = ANY(redirect_uris))",
            name="ck_oauth_client_redirects",
        ),
        sa.PrimaryKeyConstraint("client_id"),
    )
    op.create_table(
        "oauth_grants",
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("resource", sa.String(length=512), nullable=False),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("btrim(resource) <> ''", name="ck_oauth_grant_resource"),
        sa.CheckConstraint("scope = 'cedar.read'", name="ck_oauth_grant_scope"),
        sa.CheckConstraint("expires_at > created_at", name="ck_oauth_grant_expiry"),
        sa.ForeignKeyConstraint(["client_id"], ["oauth_clients.client_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "client_id", "user_id", "resource", "scope", name="uq_oauth_grant_binding"),
    )
    op.create_index("ix_oauth_grants_user_client", "oauth_grants", ["user_id", "client_id"], unique=False)
    op.create_table(
        "oauth_authorization_requests",
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("grant_id", sa.Uuid(), nullable=True),
        sa.Column("browser_binding_hash", sa.String(length=64), nullable=False),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("resource", sa.String(length=512), nullable=False),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("code_challenge", sa.String(length=43), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("browser_binding_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_request_browser"),
        sa.CheckConstraint(
            "btrim(resource) <> '' AND btrim(redirect_uri) <> ''", name="ck_oauth_request_targets"
        ),
        sa.CheckConstraint("code_challenge ~ '^[A-Za-z0-9_-]{43}$'", name="ck_oauth_request_s256"),
        sa.CheckConstraint("scope = 'cedar.read'", name="ck_oauth_request_scope"),
        sa.CheckConstraint(
            "(decided_at IS NULL AND grant_id IS NULL) OR (decided_at IS NOT NULL AND user_id IS NOT NULL AND decided_at >= created_at AND decided_at < expires_at)",
            name="ck_oauth_request_decision",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_oauth_request_expiry"),
        sa.ForeignKeyConstraint(["client_id"], ["oauth_clients.client_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["grant_id", "client_id", "user_id", "resource", "scope"],
            [
                "oauth_grants.id",
                "oauth_grants.client_id",
                "oauth_grants.user_id",
                "oauth_grants.resource",
                "oauth_grants.scope",
            ],
            name="fk_oauth_request_grant_binding",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("grant_id"),
    )
    op.create_index(
        op.f("ix_oauth_authorization_requests_expires_at"),
        "oauth_authorization_requests",
        ["expires_at"],
        unique=False,
    )
    op.create_table(
        "oauth_refresh_tokens",
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("previous_id", sa.Uuid(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_refresh_hash"),
        sa.CheckConstraint("expires_at > created_at", name="ck_oauth_refresh_expiry"),
        sa.CheckConstraint("previous_id <> id", name="ck_oauth_refresh_parent"),
        sa.CheckConstraint(
            "rotated_at >= created_at AND rotated_at < expires_at", name="ck_oauth_refresh_rotation"
        ),
        sa.ForeignKeyConstraint(
            ["grant_id", "previous_id"],
            ["oauth_refresh_tokens.grant_id", "oauth_refresh_tokens.id"],
            name="fk_oauth_refresh_previous",
        ),
        sa.ForeignKeyConstraint(["grant_id"], ["oauth_grants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("grant_id", "id", name="uq_oauth_refresh_grant_token"),
        sa.UniqueConstraint("previous_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_oauth_refresh_tokens_expires_at"), "oauth_refresh_tokens", ["expires_at"], unique=False
    )
    op.create_index(
        "uq_oauth_refresh_current",
        "oauth_refresh_tokens",
        ["grant_id"],
        unique=True,
        postgresql_where=sa.text("rotated_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_oauth_refresh_root",
        "oauth_refresh_tokens",
        ["grant_id"],
        unique=True,
        postgresql_where=sa.text("previous_id IS NULL"),
    )
    op.create_table(
        "oauth_authorization_codes",
        sa.Column("grant_id", sa.Uuid(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("code_hash ~ '^[0-9a-f]{64}$'", name="ck_oauth_code_hash"),
        sa.CheckConstraint(
            "consumed_at >= created_at AND consumed_at < expires_at", name="ck_oauth_code_consumption"
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_oauth_code_expiry"),
        sa.ForeignKeyConstraint(["grant_id"], ["oauth_authorization_requests.grant_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
        sa.UniqueConstraint("grant_id"),
    )
    op.create_index(
        op.f("ix_oauth_authorization_codes_expires_at"),
        "oauth_authorization_codes",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    # Existing installations have no representation for grants on d102.
    op.execute(
        "LOCK TABLE oauth_clients, oauth_grants, oauth_authorization_requests, "
        "oauth_authorization_codes, oauth_refresh_tokens IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM oauth_clients) THEN
                RAISE EXCEPTION 'Cannot downgrade: OAuth client data exists';
            END IF;
        END $$
    """)
    op.drop_index(op.f("ix_oauth_authorization_codes_expires_at"), table_name="oauth_authorization_codes")
    op.drop_table("oauth_authorization_codes")
    op.drop_index(
        "uq_oauth_refresh_root",
        table_name="oauth_refresh_tokens",
        postgresql_where=sa.text("previous_id IS NULL"),
    )
    op.drop_index(
        "uq_oauth_refresh_current",
        table_name="oauth_refresh_tokens",
        postgresql_where=sa.text("rotated_at IS NULL AND revoked_at IS NULL"),
    )
    op.drop_index(op.f("ix_oauth_refresh_tokens_expires_at"), table_name="oauth_refresh_tokens")
    op.drop_table("oauth_refresh_tokens")
    op.drop_index(op.f("ix_oauth_authorization_requests_expires_at"), table_name="oauth_authorization_requests")
    op.drop_table("oauth_authorization_requests")
    op.drop_index("ix_oauth_grants_user_client", table_name="oauth_grants")
    op.drop_table("oauth_grants")
    op.drop_table("oauth_clients")
