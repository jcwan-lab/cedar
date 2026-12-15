"""Record a single acceptance decision per saved dataset draft version."""

from alembic import op
import sqlalchemy as sa

revision = "d101_dataset_draft_reviews"
down_revision = "c3e4a8d9f201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dataset_draft_reviews",
        sa.Column("draft_version_id", sa.Uuid(), sa.ForeignKey("draft_versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), sa.ForeignKey("annotation_revisions.id", ondelete="RESTRICT")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("dataset_draft_reviews")
