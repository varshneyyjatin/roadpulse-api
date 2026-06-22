"""add trn_user_notification_preferences

Revision ID: 20260525_notif_prefs
Revises:
Create Date: 2026-05-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260525_notif_prefs"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trn_user_notification_preferences",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("alert_blacklist", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("alert_whitelist", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("alert_unlisted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["mst_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(
        "idx_notif_prefs_user",
        "trn_user_notification_preferences",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_notif_prefs_user", table_name="trn_user_notification_preferences")
    op.drop_table("trn_user_notification_preferences")
