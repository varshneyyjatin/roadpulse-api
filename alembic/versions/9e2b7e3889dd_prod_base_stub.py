"""prod base stub — placeholder for existing production revision

Revision ID: 9e2b7e3889dd
Revises:
Create Date: 2026-06-17

"""
from typing import Sequence, Union

revision: str = "9e2b7e3889dd"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
