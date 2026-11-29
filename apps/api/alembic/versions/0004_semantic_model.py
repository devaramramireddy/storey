"""Semantic model: calculated fields, measures and relationships (SEM-1..3, FRM-2).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _common() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "calculated_field",
        *_common(),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("formula", sa.String(2000), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_calculated_field_dataset_id", "calculated_field", ["dataset_id"])
    op.create_index(
        "uq_calculated_field_name",
        "calculated_field",
        ["dataset_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_table(
        "measure",
        *_common(),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("description", sa.String(500), nullable=False, server_default=""),
        sa.Column("formula", sa.String(2000), nullable=False),
        sa.Column("format", sa.String(10), nullable=False, server_default="number"),
        sa.Column("decimals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3)),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("certified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("format IN ('number','currency','percent')", name="ck_measure_format"),
    )
    op.create_index("ix_measure_workspace_id", "measure", ["workspace_id"])
    op.create_index("ix_measure_dataset_id", "measure", ["dataset_id"])
    op.create_index(
        "uq_measure_name", "measure", ["dataset_id", sa.text("lower(name)")], unique=True
    )
    op.create_table(
        "relationship",
        *_common(),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "from_dataset_id",
            sa.Uuid(),
            sa.ForeignKey("dataset.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_column", sa.String(63), nullable=False),
        sa.Column(
            "to_dataset_id",
            sa.Uuid(),
            sa.ForeignKey("dataset.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("to_column", sa.String(63), nullable=False),
        sa.Column("cardinality", sa.String(20), nullable=False),
        sa.CheckConstraint(
            "cardinality IN ('many_to_one','one_to_one')", name="ck_relationship_cardinality"
        ),
    )
    op.create_index("ix_relationship_workspace_id", "relationship", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("relationship")
    op.drop_table("measure")
    op.drop_table("calculated_field")
