from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, String, Text,
    func, JSON, SmallInteger, Integer
)
from sqlalchemy.orm import relationship
from ..base import Base, get_table_args, get_fk_name

class MstConnectedCamera(Base):
    """
    A device (camera, boom barrier, etc.) connected/mapped to a primary MstCamera.
    Holds the device's connection details, and (via trigger_config_id) the
    medium/condition/trigger_via config that decides when and how it acts/pushes data.
    """
    __tablename__ = "mst_connected_camera"
    __table_args__ = get_table_args()

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_id = Column(Integer, ForeignKey(get_fk_name("mst_camera", "camera_id"), ondelete="CASCADE"),
                        nullable=False, index=True)
    trigger_config_id = Column(Integer, ForeignKey(get_fk_name("mst_trigger_config", "id"), ondelete="SET NULL"),
                                nullable=True, index=True)
    # Per-device on/off switch for the linked trigger_config. Lets you turn triggering off for
    # just this connected camera without touching the shared MstTriggerConfig.enabled (which
    # would affect every other connected camera sharing the same config) and without detaching it.
    # Effective "is this device's trigger active" = trigger_enabled AND trigger_config.enabled.
    trigger_enabled = Column(Boolean, default=True, nullable=False, server_default="true")

    # Device connection info
    user_name = Column(String(100), nullable=True)
    password = Column(String(255), nullable=True)
    ip_address = Column(String(45), nullable=True)
    port = Column(SmallInteger, nullable=True)
    rtsp_path = Column(String(500), nullable=True)
    extra_data = Column(JSON, nullable=True)

    disabled = Column(Boolean, default=False, nullable=False, index=True)
    remarks = Column(Text, nullable=True)

    created_by = Column(String(50), nullable=False)
    updated_by = Column(String(50), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime, nullable=True)
    deleted_by = Column(String(50), nullable=True)

    # Relationships
    camera = relationship("MstCamera", back_populates="connected_cameras")
    trigger_config = relationship("MstTriggerConfig", back_populates="connected_cameras")
