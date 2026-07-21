from sqlalchemy import (
    Column, DateTime, ForeignKey, String, Integer, func, JSON
)
from sqlalchemy.orm import relationship
from ...base import Base, get_table_args, get_fk_name

class TrnProofAsset(Base):
    """
    Proof/evidence images for a single vehicle detection event, submitted by an
    edge box in one request. One row per (camId, plateNumber, detectionTime)
    submission; asset_path holds a JSON list of every snapshot saved for that
    event, e.g. [{"id": <triggerCameraId>, "path": "media/evidence/.../x.jpg"}, ...],
    since a single detection can carry snapshots from multiple trigger/connected
    cameras. Physical files live on disk under
    media/evidence/{location_name}/{date}/{device_id}/{filename}.
    """
    __tablename__ = "trn_proof_asset"
    __table_args__ = get_table_args()

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_id = Column(Integer, ForeignKey(get_fk_name("mst_camera", "camera_id"), ondelete="RESTRICT"),
                        nullable=False, index=True)
    vehicle_number = Column(String(20), nullable=False, index=True)
    detection_time = Column(DateTime, nullable=False, index=True)
    asset_path = Column(JSON, nullable=False)

    created_by = Column(String(50), nullable=False)
    updated_by = Column(String(50), nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    camera = relationship("MstCamera")
