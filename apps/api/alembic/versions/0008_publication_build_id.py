"""Publication.build_id: only the latest publish may go live (M1.5 review C1).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("publication", sa.Column("build_id", postgresql.UUID(as_uuid=True)))


def downgrade() -> None:
    op.drop_column("publication", "build_id")
