"""Publications and invited-viewer grants (PUB-1, PUB-2, ADR 0016).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "publication",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dashboard_id",
            sa.Uuid(),
            sa.ForeignKey("dashboard.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("slug", sa.String(32), nullable=False, unique=True),
        sa.Column("visibility", sa.String(10), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("k_threshold", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("spec", postgresql.JSONB(), nullable=False),
        sa.Column("extract_path", sa.Text()),
        sa.Column("extract_sha256", sa.String(64)),
        sa.Column("suppressed_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "visibility IN ('private','invited','public')", name="ck_publication_visibility"
        ),
        sa.CheckConstraint(
            "status IN ('building','live','failed','unpublished')", name="ck_publication_status"
        ),
        sa.CheckConstraint("k_threshold >= 5", name="ck_publication_k"),
    )
    op.create_index("ix_publication_workspace_id", "publication", ["workspace_id"])
    op.create_table(
        "publication_grant",
        sa.Column(
            "publication_id",
            sa.Uuid(),
            sa.ForeignKey("publication.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("email", sa.String(320), primary_key=True),
        sa.CheckConstraint("email = lower(email)", name="ck_publication_grant_lower"),
    )


def downgrade() -> None:
    op.drop_table("publication_grant")
    op.drop_table("publication")
