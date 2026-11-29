"""Publication chat enablement and monthly token budget (CHT-6).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "publication",
        sa.Column("chat_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "publication",
        sa.Column("monthly_token_budget", sa.Integer(), nullable=False, server_default="100000"),
    )
    op.create_check_constraint(
        "ck_publication_monthly_token_budget",
        "publication",
        "monthly_token_budget >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_publication_monthly_token_budget", "publication", type_="check")
    op.drop_column("publication", "monthly_token_budget")
    op.drop_column("publication", "chat_enabled")
