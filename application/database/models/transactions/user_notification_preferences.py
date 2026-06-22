from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, func, Index
from sqlalchemy.orm import relationship
from ...base import Base, get_table_args, get_fk_name


class TrnUserNotificationPreferences(Base):
    """
    Per-user toggles for vehicle detection alert categories.
    """
    __tablename__ = "trn_user_notification_preferences"
    __table_args__ = get_table_args(
        Index("idx_notif_prefs_user", "user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey(get_fk_name("mst_users", "id"), ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    alert_blacklist = Column(Boolean, default=True, nullable=False)
    alert_whitelist = Column(Boolean, default=True, nullable=False)
    alert_unlisted = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    user = relationship("MstUser", back_populates="notification_preferences")
