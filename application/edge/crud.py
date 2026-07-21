"""
CRUD operations for Edge Box configuration.
"""
from datetime import datetime
from sqlalchemy.orm import Session, joinedload
from typing import Optional, List
from application.database.models.compute_box import MstComputeBox
from application.database.models.location import MstLocation
from application.database.models.company import MstCompany
from application.database.models.checkpoint import MstCheckpoint
from application.database.models.camera import MstCamera
from application.database.models.connected_camera import MstConnectedCamera
from application.database.models.transactions.proof_asset import TrnProofAsset

def get_compute_box_by_mac(db: Session, mac_address: str) -> Optional[MstComputeBox]:
    """Retrieve compute box by MAC address."""
    return (
        db.query(MstComputeBox)
        .filter(MstComputeBox.mac_address == mac_address)
        .first()
    )

def get_location_by_id(db: Session, location_id: int) -> Optional[MstLocation]:
    """Retrieve location by primary key."""
    return (
        db.query(MstLocation)
        .filter(MstLocation.location_id == location_id)
        .first()
    )

def get_company_by_id(db: Session, company_id: int) -> Optional[MstCompany]:
    """Retrieve company by primary key."""
    return (
        db.query(MstCompany)
        .filter(MstCompany.id == company_id)
        .first()
    )

def get_checkpoints_with_cameras(
    db: Session, 
    location_id: int, 
    box_id: int
) -> List[MstCheckpoint]:
    """
    Retrieve all checkpoints for a location with associated cameras.
    
    Uses eager loading to fetch related cameras in a single query,
    preventing N+1 query issues. Only loads required camera fields.
    """
    return (
        db.query(MstCheckpoint)
        .filter(MstCheckpoint.location_id == location_id)
        .options(
            joinedload(MstCheckpoint.cameras).load_only(
                MstCamera.camera_id,
                MstCamera.box_id,
                MstCamera.ip_address,
                MstCamera.roi,
                MstCamera.camera_name,
                MstCamera.username,
                MstCamera.password_hash,
                MstCamera.updated_at,
                MstCamera.direction_enabled,
                MstCamera.direction_config,
            ),
            # Eager-load connected devices + their trigger configs too, so building
            # additionalFeatures below doesn't fire an extra query per camera.
            joinedload(MstCheckpoint.cameras)
            .joinedload(MstCamera.connected_cameras)
            .joinedload(MstConnectedCamera.trigger_config),
        )
        .all()
    )

def get_cameras_by_checkpoint_and_box(
    db: Session,
    checkpoint_id: int,
    box_id: int
) -> List[MstCamera]:
    """Retrieve cameras for a specific checkpoint and compute box."""
    return (
        db.query(MstCamera)
        .filter(
            MstCamera.checkpoint_id == checkpoint_id,
            MstCamera.box_id == box_id
        )
        .all()
    )

def get_camera_by_id(db: Session, camera_id: int) -> Optional[MstCamera]:
    """Retrieve an active camera by primary key, used to resolve device_id/location for proof uploads."""
    return (
        db.query(MstCamera)
        .filter(MstCamera.camera_id == camera_id, MstCamera.is_deleted == False)
        .first()
    )

def get_camera_by_device_id(db: Session, device_id: str) -> Optional[MstCamera]:
    """
    Retrieve an active camera by its device_id (e.g. "CAM-1-1") - the identifier
    edge boxes actually know, as opposed to the internal numeric camera_id PK.
    """
    return (
        db.query(MstCamera)
        .filter(MstCamera.device_id == device_id, MstCamera.is_deleted == False)
        .first()
    )

def get_connected_camera_by_id(db: Session, connected_camera_id: int) -> Optional[MstConnectedCamera]:
    """Retrieve an active connected/trigger camera by its primary key (the childCamId edge boxes echo back)."""
    return (
        db.query(MstConnectedCamera)
        .filter(MstConnectedCamera.id == connected_camera_id, MstConnectedCamera.is_deleted == False)
        .first()
    )

def create_proof_asset(
    db: Session,
    camera_id: int,
    vehicle_number: str,
    detection_time: datetime,
    asset_path: list,
    created_by: str
) -> TrnProofAsset:
    """
    Persist the DB record for an uploaded proof/evidence event. asset_path is a
    list of {"id": <triggerCameraId or None>, "path": <on-disk path>} entries,
    one per snapshot saved for this detection event.
    """
    proof_asset = TrnProofAsset(
        camera_id=camera_id,
        vehicle_number=vehicle_number,
        detection_time=detection_time,
        asset_path=asset_path,
        created_by=created_by,
        updated_by=created_by
    )
    db.add(proof_asset)
    db.commit()
    db.refresh(proof_asset)
    return proof_asset
