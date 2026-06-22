"""add direction_enabled and direction_config to mst_camera

Revision ID: 20260617_camera_direction
Revises: 20260525_notif_prefs
Create Date: 2026-06-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260617_camera_direction"
down_revision: Union[str, None] = "9e2b7e3889dd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "mst_camera",
        sa.Column(
            "direction_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "mst_camera",
        sa.Column("direction_config", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("mst_camera", "direction_config")
    op.drop_column("mst_camera", "direction_enabled")
