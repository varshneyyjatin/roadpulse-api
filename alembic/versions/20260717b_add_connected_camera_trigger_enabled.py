"""add trigger_enabled to mst_connected_camera

Revision ID: 20260717b_trigger_enabled
Revises: 20260717_conn_camera
Create Date: 2026-07-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260717b_trigger_enabled"
down_revision: Union[str, None] = "20260717_conn_camera"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "mst_connected_camera",
        sa.Column(
            "trigger_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("mst_connected_camera", "trigger_enabled")
