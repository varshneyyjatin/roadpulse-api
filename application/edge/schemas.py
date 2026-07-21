"""
Pydantic schemas for Edge Box configuration API.
"""
from typing import List, Optional, Dict
from pydantic import BaseModel
from datetime import datetime

class CameraConfigSchema(BaseModel):
    """Camera configuration with network details and ROI settings."""
    camera_id: int
    device_id: str
    compute_box_id: int
    camera_ip_add: str
    box_ip_add: str
    rtsp_path: Optional[str] = None
    roi: Optional[Dict] = None
    loi: Optional[Dict] = None
    camera_name: str
    user_name: Optional[str] = None
    password: Optional[str] = None
    directions: Optional[Dict] = None
    # Built entirely in application.edge.utils.build_additional_features from
    # MstConnectedCamera + MstTriggerConfig - kept as a plain Dict (not a strict
    # nested model) so its key order is preserved exactly as constructed: medium,
    # enabled, conditon, trigger_through, the dynamic f"{trigger_through}_config"
    # key, then camera_configs last. A declared Pydantic model would always push
    # any dynamic/extra field to the very end regardless of dict insertion order.
    additionalFeatures: List[Dict] = []

class CheckpointSchema(BaseModel):
    """Checkpoint representing a monitoring point with associated cameras."""
    direction: Optional[str] = None
    checkpoint_name: str
    checkpoint_id: int
    camera_config: List[CameraConfigSchema]

class LocationSchema(BaseModel):
    """Complete site configuration for edge box operation."""
    company_id: int
    location_name: str
    location_id: int
    company_name: str
    checkpoints: List[CheckpointSchema]
    latest_updated_at: Optional[datetime]

class VehicleLookupRequest(BaseModel):
    """Request schema for vehicle blacklist lookup."""
    plate_number: str
    vehicle_type: Optional[str] = None

class EdgeBoxBlacklistInfoSchemaResponse(BaseModel):
    """Response schema for vehicle blacklist information."""
    plate_number: str
    vehicle_id: int
    vehicle_type: Optional[str] = None
    is_blacklisted: Optional[bool] = None
    is_whitelisted: Optional[bool] = None
    watchlist_id: Optional[int] = None

class VehicleDetectionRequest(BaseModel):
    """Combined request schema for vehicle detection with logging."""
    plate_number: str
    vehicle_type: Optional[str] = None
    timestamp: str
    location_id: int
    data: Dict
    checkpoint_id: Optional[int] = None
    driver_id: Optional[int] = None

class VehicleDetectionResponse(BaseModel):
    """Combined response schema for vehicle detection."""
    vehicle_id: int
    plate_number: str
    vehicle_type: Optional[str] = None
    is_blacklisted: bool
    is_whitelisted: bool
    watchlist_id: Optional[int] = None
    log_status: str
    log_id: int
    notification_sent: bool
    notification_count: Optional[int] = None

class TriggerCameraSnapshot(BaseModel):
    """One image captured by a trigger/connected camera for a detection event."""
    triggerCameraId: str
    triggerCameraImage: str  # base64-encoded image, optionally a data:image/...;base64, URI

class ProofAssetUploadRequest(BaseModel):
    """Request body an edge box posts to /edge/proof-asset for a detection event."""
    camId: str
    plateNumber: str
    detectionTime: str
    triggerCameraSnapshots: List[TriggerCameraSnapshot]

class ProofAssetResponse(BaseModel):
    """Response schema after an edge box uploads proof/evidence images."""
    id: int
    camera_id: int
    vehicle_number: str
    detection_time: datetime
    asset_path: List[Dict]