"""Add deployment_scope and intelligence_json to incidents.

Revision ID: 0002_add_intelligence_and_scope
Revises: 0001_initial_foundation
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_add_intelligence_and_scope"
down_revision: Union[str, None] = "0001_initial_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "incidents",
        sa.Column(
            "deployment_scope",
            sa.String(length=64),
            nullable=False,
            server_default="district_command",
        ),
    )
    op.add_column(
        "incidents",
        sa.Column("intelligence_json", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("incidents", "intelligence_json")
    op.drop_column("incidents", "deployment_scope")
