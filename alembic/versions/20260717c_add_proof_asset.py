"""add trn_proof_asset table

Revision ID: 20260717c_proof_asset
Revises: 20260717b_trigger_enabled
Create Date: 2026-07-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260717c_proof_asset"
down_revision: Union[str, None] = "20260717b_trigger_enabled"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trn_proof_asset",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("camera_id", sa.Integer(),
                   sa.ForeignKey("mst_camera.camera_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vehicle_number", sa.String(20), nullable=False),
        sa.Column("detection_time", sa.DateTime(), nullable=False),
        sa.Column("asset_path", sa.String(500), nullable=False),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("updated_by", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_trn_proof_asset_camera_id", "trn_proof_asset", ["camera_id"])
    op.create_index("ix_trn_proof_asset_vehicle_number", "trn_proof_asset", ["vehicle_number"])
    op.create_index("ix_trn_proof_asset_detection_time", "trn_proof_asset", ["detection_time"])


def downgrade() -> None:
    op.drop_table("trn_proof_asset")
