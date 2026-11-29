"""Ingestion: uploads, datasets, immutable snapshots and their columns (ING-1..8).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        )
    ]


def upgrade() -> None:
    op.add_column(
        "workspace", sa.Column("max_upload_mb", sa.Integer(), server_default="200", nullable=False)
    )
    op.create_table(
        "dataset",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column("current_snapshot_id", sa.Uuid()),
        sa.Column("pinned_snapshot_id", sa.Uuid()),
        *_timestamps(),
    )
    op.create_index("ix_dataset_workspace_id", "dataset", ["workspace_id"])
    op.create_index(
        "uq_dataset_workspace_name",
        "dataset",
        ["workspace_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_table(
        "upload",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("extension", sa.String(10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("format", sa.String(10)),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("proposal", postgresql.JSONB()),
        sa.Column("confirmation", postgresql.JSONB()),
        sa.Column("dataset_id", sa.Uuid(), sa.ForeignKey("dataset.id", ondelete="SET NULL")),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        *_timestamps(),
    )
    op.create_index("ix_upload_workspace_id", "upload", ["workspace_id"])
    op.create_table(
        "snapshot",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "dataset_id", sa.Uuid(), sa.ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspace.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("upload_id", sa.Uuid(), sa.ForeignKey("upload.id", ondelete="SET NULL")),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("row_count", sa.BigInteger(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_snapshot_dataset_id", "snapshot", ["dataset_id"])
    op.create_index("ix_snapshot_workspace_id", "snapshot", ["workspace_id"])
    op.create_foreign_key(
        "fk_dataset_current_snapshot", "dataset", "snapshot", ["current_snapshot_id"], ["id"]
    )
    op.create_foreign_key(
        "fk_dataset_pinned_snapshot", "dataset", "snapshot", ["pinned_snapshot_id"], ["id"]
    )
    op.create_table(
        "snapshot_column",
        sa.Column(
            "snapshot_id",
            sa.Uuid(),
            sa.ForeignKey("snapshot.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
    )
    # Snapshots are immutable (ING-2): only their dataset/upload links may change via cascades.
    op.execute(
        """
        CREATE FUNCTION snapshot_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.path IS DISTINCT FROM OLD.path
               OR NEW.source_sha256 IS DISTINCT FROM OLD.source_sha256
               OR NEW.row_count IS DISTINCT FROM OLD.row_count
               OR NEW.dataset_id IS DISTINCT FROM OLD.dataset_id THEN
                RAISE EXCEPTION 'snapshot is immutable' USING ERRCODE = 'insufficient_privilege';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER snapshot_immutable BEFORE UPDATE ON snapshot "
        "FOR EACH ROW EXECUTE FUNCTION snapshot_immutable();"
    )


def downgrade() -> None:
    op.drop_table("snapshot_column")
    op.drop_constraint("fk_dataset_pinned_snapshot", "dataset", type_="foreignkey")
    op.drop_constraint("fk_dataset_current_snapshot", "dataset", type_="foreignkey")
    op.drop_table("snapshot")
    op.execute("DROP FUNCTION IF EXISTS snapshot_immutable()")
    op.drop_table("upload")
    op.drop_table("dataset")
    op.drop_column("workspace", "max_upload_mb")
