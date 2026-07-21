"""add mst_trigger_config and mst_connected_camera tables

Revision ID: 20260717_conn_camera
Revises: 20260617_camera_direction
Create Date: 2026-07-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260717_conn_camera"
down_revision: Union[str, None] = "20260617_camera_direction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mst_trigger_config",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("config_name", sa.String(200), nullable=True),
        sa.Column("medium", sa.String(50), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("condition", sa.JSON(), nullable=True),
        sa.Column("trigger_via", sa.String(50), nullable=True),
        sa.Column("trigger_config", sa.JSON(), nullable=True),
        sa.Column("disabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("updated_by", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(50), nullable=True),
    )
    op.create_index("ix_mst_trigger_config_medium", "mst_trigger_config", ["medium"])
    op.create_index("ix_mst_trigger_config_trigger_via", "mst_trigger_config", ["trigger_via"])
    op.create_index("ix_mst_trigger_config_disabled", "mst_trigger_config", ["disabled"])
    op.create_index("ix_mst_trigger_config_is_deleted", "mst_trigger_config", ["is_deleted"])

    op.create_table(
        "mst_connected_camera",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("camera_id", sa.Integer(),
                   sa.ForeignKey("mst_camera.camera_id", ondelete="CASCADE"), nullable=False),
        sa.Column("trigger_config_id", sa.Integer(),
                   sa.ForeignKey("mst_trigger_config.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_name", sa.String(100), nullable=True),
        sa.Column("password", sa.String(255), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("port", sa.SmallInteger(), nullable=True),
        sa.Column("rtsp_path", sa.String(500), nullable=True),
        sa.Column("extra_data", sa.JSON(), nullable=True),
        sa.Column("disabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("updated_by", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_by", sa.String(50), nullable=True),
    )
    op.create_index("ix_mst_connected_camera_camera_id", "mst_connected_camera", ["camera_id"])
    op.create_index("ix_mst_connected_camera_trigger_config_id", "mst_connected_camera", ["trigger_config_id"])
    op.create_index("ix_mst_connected_camera_disabled", "mst_connected_camera", ["disabled"])
    op.create_index("ix_mst_connected_camera_is_deleted", "mst_connected_camera", ["is_deleted"])


def downgrade() -> None:
    op.drop_table("mst_connected_camera")
    op.drop_table("mst_trigger_config")
