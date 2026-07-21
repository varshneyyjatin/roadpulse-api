"""convert trn_proof_asset.asset_path to json (list of {id, path} per snapshot)

Revision ID: 20260717d_proof_asset_json
Revises: 20260717c_proof_asset
Create Date: 2026-07-20

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260717d_proof_asset_json"
down_revision: Union[str, None] = "20260717c_proof_asset"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "trn_proof_asset",
        "asset_path",
        type_=sa.JSON(),
        postgresql_using="jsonb_build_array(jsonb_build_object('id', null, 'path', asset_path))",
        nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "trn_proof_asset",
        "asset_path",
        type_=sa.String(500),
        postgresql_using="asset_path->0->>'path'",
        nullable=False,
    )
