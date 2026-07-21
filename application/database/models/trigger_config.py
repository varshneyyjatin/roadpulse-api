from sqlalchemy import (
    Boolean, Column, DateTime, String, Text,
    func, JSON, Integer
)
from sqlalchemy.orm import relationship
from ..base import Base, get_table_args

class MstTriggerConfig(Base):
    """
    Reusable trigger/feature configuration for connected devices (cameras, boom barriers, etc).
    One row can be shared by many MstConnectedCamera rows (many-to-one) so that identical
    configs are edited once instead of duplicated per device.
    """
    __tablename__ = "mst_trigger_config"
    __table_args__ = get_table_args()

    id = Column(Integer, primary_key=True, autoincrement=True)
    config_name = Column(String(200), nullable=True)

    medium = Column(String(50), nullable=False, index=True)
    # Values: 'camera', 'boom_barrier', ... (dynamic, not DB-enforced)

    enabled = Column(Boolean, default=False, nullable=False)
    condition = Column(JSON, nullable=True)

    trigger_via = Column(String(50), nullable=True, index=True)
    # Values: 'api', 'mqtt', ... (dynamic, not DB-enforced)

    trigger_config = Column(JSON, nullable=True)
    # Shape depends on trigger_via, e.g.
    # trigger_via='api'  -> {"url": "...", "headers": {...}, "timeout": 5}
    # trigger_via='mqtt' -> {"topic": "...", "qos": 1, "host": "...", "port": 1883}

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
    connected_cameras = relationship("MstConnectedCamera", back_populates="trigger_config")
