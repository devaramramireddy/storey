"""Column classification per dataset (ING-5).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dataset_column",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False),
        sa.Column("pii_type", sa.String(30)),
        sa.Column("quasi_identifier", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("detected_classification", sa.String(20), nullable=False),
        sa.Column("detected_pii_type", sa.String(30)),
        sa.Column("source", sa.String(10), nullable=False, server_default="detected"),
        sa.Column("reviewed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("user_account.id")),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "classification IN ('public','internal','confidential','restricted')",
            name="ck_dataset_column_classification",
        ),
        sa.CheckConstraint("source IN ('detected','user')", name="ck_dataset_column_source"),
    )
    op.create_index("ix_dataset_column_dataset_id", "dataset_column", ["dataset_id"])
    op.create_index(
        "uq_dataset_column_name",
        "dataset_column",
        ["dataset_id", sa.text("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("dataset_column")
