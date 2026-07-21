"""
API routes for connected-camera (additional feature) management.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from application.database.session import get_db
from application.auth.utils import get_current_user
from application.camera import crud
from application.camera.schemas import (
    ConnectedCameraCreate,
    BulkConnectedCameraCreate,
    ConnectedCameraUpdate,
    TriggerConfigUpdate,
    TriggerConfigPayload,
)
from application.database.models.trigger_config import MstTriggerConfig
from application.helpers.logger import get_logger

logger = get_logger("camera")
router = APIRouter(prefix="/cameras", tags=["Connected Cameras"])
trigger_config_router = APIRouter(prefix="/trigger-configs", tags=["Trigger Configs"])


def _require_creator(current_user):
    """Trigger Config library is creator-only - no other role may view or manage it."""
    if current_user.role != "creator":
        logger.warning(f"Access Denied :: UserID -> {current_user.user_id} :: Role -> {current_user.role} :: Reason -> Trigger config library is creator-only")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied. Only creators can access trigger configs.")


def _serialize_trigger_config(db: Session, config):
    if config is None:
        return None
    return {
        "id": config.id,
        "config_name": config.config_name,
        "medium": config.medium,
        "enabled": config.enabled,
        "condition": config.condition,
        "trigger_via": config.trigger_via,
        "trigger_config": config.trigger_config,
        "shared_by_count": crud.count_connected_cameras_using_config(db, config.id),
    }


def _serialize_connected_camera(db: Session, connected_camera):
    config = connected_camera.trigger_config
    return {
        "id": connected_camera.id,
        "camera_id": connected_camera.camera_id,
        "user_name": connected_camera.user_name,
        "ip_address": connected_camera.ip_address,
        "port": connected_camera.port,
        "rtsp_path": connected_camera.rtsp_path,
        "extra_data": connected_camera.extra_data,
        "disabled": connected_camera.disabled,
        "trigger_enabled": connected_camera.trigger_enabled,
        "effective_enabled": bool(connected_camera.trigger_enabled and config and config.enabled),
        "trigger_config": _serialize_trigger_config(db, config),
    }


def _authorize_camera_access(db: Session, camera_id: int, current_user):
    """Connected-camera management is creator-only - no other role may view or manage it."""
    _require_creator(current_user)

    camera_info = crud.get_camera_with_company(db, camera_id)
    if not camera_info:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")

    return camera_info


@router.get("/by-checkpoint/{checkpoint_id}")
def list_cameras_by_checkpoint(
    checkpoint_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List primary cameras mapped to a checkpoint (used to drive the Company/Location/Checkpoint/Camera cascade)."""
    _require_creator(current_user)

    checkpoint_info = crud.get_checkpoint_with_company(db, checkpoint_id)
    if not checkpoint_info:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checkpoint not found")

    cameras = crud.get_cameras_by_checkpoint(db, checkpoint_id)
    return {
        "checkpoint_id": checkpoint_id,
        "count": len(cameras),
        "cameras": [
            {
                "camera_id": c.camera_id,
                "camera_name": c.camera_name,
                "device_id": c.device_id,
                "ip_address": c.ip_address,
                "disabled": c.disabled,
            }
            for c in cameras
        ],
    }


@router.get("/{camera_id}")
def get_camera_details(
    camera_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Full details of a primary camera, for the details card shown after selecting it."""
    _authorize_camera_access(db, camera_id, current_user)

    result = crud.get_camera_detail(db, camera_id)
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")

    camera, location_name, checkpoint_name = result
    return {
        "camera_id": camera.camera_id,
        "camera_name": camera.camera_name,
        "device_id": camera.device_id,
        "camera_type": camera.camera_type,
        "camera_model": camera.camera_model,
        "rtsp_path": camera.rtsp_path,
        "fps": camera.fps,
        "ip_address": camera.ip_address,
        "username": camera.username,
        "deployment_type": camera.deployment_type,
        "installed_on": camera.installed_on.isoformat() if camera.installed_on else None,
        "disabled": camera.disabled,
        "direction_enabled": camera.direction_enabled,
        "remarks": camera.remarks,
        "checkpoint_id": camera.checkpoint_id,
        "checkpoint_name": checkpoint_name,
        "location_id": camera.location_id,
        "location_name": location_name,
    }


@router.get("/{camera_id}/connected-cameras")
def list_connected_cameras(
    camera_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all connected devices (cameras, boom barriers, etc.) mapped to a primary camera."""
    _authorize_camera_access(db, camera_id, current_user)

    connected_cameras = crud.get_connected_cameras_by_camera(db, camera_id)
    return {
        "camera_id": camera_id,
        "count": len(connected_cameras),
        "connected_cameras": [_serialize_connected_camera(db, cc) for cc in connected_cameras],
    }


@router.post("/{camera_id}/connected-cameras", status_code=status.HTTP_201_CREATED)
def create_connected_camera(
    camera_id: int,
    payload: ConnectedCameraCreate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add one connected device under a primary camera, optionally mapped to an existing trigger config."""
    _authorize_camera_access(db, camera_id, current_user)

    trigger_config_id = payload.trigger_config_id
    if trigger_config_id is not None:
        existing = db.query(MstTriggerConfig).filter(
            MstTriggerConfig.id == trigger_config_id,
            MstTriggerConfig.is_deleted == False
        ).first()
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="trigger_config_id not found")

    effective_trigger_enabled = payload.trigger_enabled if payload.trigger_enabled is not None else True
    if effective_trigger_enabled and trigger_config_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="trigger_config_id is required when trigger_enabled is true (the default)."
        )

    connected_camera = crud.create_connected_camera(
        db, camera_id, payload, trigger_config_id, current_user.username
    )
    db.commit()
    db.refresh(connected_camera)

    logger.info(f"Connected Camera Created :: UserID -> {current_user.user_id} :: CameraID -> {camera_id} :: ConnectedCameraID -> {connected_camera.id}")
    return _serialize_connected_camera(db, connected_camera)


@router.post("/{camera_id}/connected-cameras/bulk", status_code=status.HTTP_201_CREATED)
def bulk_create_connected_cameras(
    camera_id: int,
    payload: BulkConnectedCameraCreate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Add multiple connected devices under a primary camera that all map to the SAME
    existing trigger_config_id. Use this when several devices share the identical
    mapping (Case 1 / shared part of Case 3).
    """
    _authorize_camera_access(db, camera_id, current_user)

    if payload.trigger_config_id is not None:
        existing = db.query(MstTriggerConfig).filter(
            MstTriggerConfig.id == payload.trigger_config_id,
            MstTriggerConfig.is_deleted == False
        ).first()
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="trigger_config_id not found")
    else:
        any_trigger_enabled = any(
            (d.trigger_enabled if d.trigger_enabled is not None else True) for d in payload.devices
        )
        if any_trigger_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="trigger_config_id is required - at least one device has trigger_enabled true (the default)."
            )

    connected_cameras = crud.bulk_create_connected_cameras(
        db, camera_id, payload.trigger_config_id, payload.devices, current_user.username
    )
    db.commit()
    for cc in connected_cameras:
        db.refresh(cc)

    logger.info(f"Bulk Connected Cameras Created :: UserID -> {current_user.user_id} :: CameraID -> {camera_id} :: Count -> {len(connected_cameras)}")
    return {
        "camera_id": camera_id,
        "count": len(connected_cameras),
        "connected_cameras": [_serialize_connected_camera(db, cc) for cc in connected_cameras],
    }


@router.put("/connected-cameras/{connected_camera_id}")
def update_connected_camera(
    connected_camera_id: int,
    payload: ConnectedCameraUpdate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Update connection details of a connected device, and/or re-point trigger_config_id to a
    different EXISTING config (or clear it with null). Never edits/creates trigger config content.
    """
    connected_camera = crud.get_connected_camera(db, connected_camera_id)
    if not connected_camera:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connected camera not found")

    _authorize_camera_access(db, connected_camera.camera_id, current_user)

    update_data = payload.dict(exclude_unset=True)
    final_trigger_enabled = update_data.get("trigger_enabled", connected_camera.trigger_enabled)
    final_trigger_config_id = (
        update_data["trigger_config_id"] if "trigger_config_id" in update_data else connected_camera.trigger_config_id
    )

    if final_trigger_enabled and final_trigger_config_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="trigger_config_id is required when trigger_enabled is true."
        )

    if final_trigger_config_id is not None and "trigger_config_id" in update_data:
        existing = db.query(MstTriggerConfig).filter(
            MstTriggerConfig.id == final_trigger_config_id,
            MstTriggerConfig.is_deleted == False
        ).first()
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="trigger_config_id not found")

    crud.update_connected_camera_device(db, connected_camera, payload, current_user.username)
    db.commit()
    db.refresh(connected_camera)

    logger.info(f"Connected Camera Updated :: UserID -> {current_user.user_id} :: ConnectedCameraID -> {connected_camera_id}")
    return _serialize_connected_camera(db, connected_camera)


@router.put("/connected-cameras/{connected_camera_id}/trigger-config")
def update_connected_camera_trigger_config(
    connected_camera_id: int,
    payload: TriggerConfigUpdate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Update the trigger config of a connected device.
    apply_scope='shared' edits the config in place - every connected camera sharing it changes too.
    apply_scope='only_this' detaches this connected camera onto its own cloned config first
    (only when the config is actually shared), so siblings are unaffected.
    """
    connected_camera = crud.get_connected_camera(db, connected_camera_id)
    if not connected_camera:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connected camera not found")

    _authorize_camera_access(db, connected_camera.camera_id, current_user)

    updated_config = crud.update_trigger_config_scoped(db, connected_camera, payload, current_user.username)
    db.commit()
    db.refresh(connected_camera)
    db.refresh(updated_config)

    logger.info(f"Trigger Config Updated :: UserID -> {current_user.user_id} :: ConnectedCameraID -> {connected_camera_id} :: TriggerConfigID -> {updated_config.id} :: Scope -> {payload.apply_scope.value}")
    return _serialize_connected_camera(db, connected_camera)


@router.delete("/connected-cameras/{connected_camera_id}")
def delete_connected_camera(
    connected_camera_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Soft-delete a connected device."""
    connected_camera = crud.get_connected_camera(db, connected_camera_id)
    if not connected_camera:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connected camera not found")

    _authorize_camera_access(db, connected_camera.camera_id, current_user)

    crud.soft_delete_connected_camera(db, connected_camera, current_user.username)
    db.commit()

    logger.info(f"Connected Camera Deleted :: UserID -> {current_user.user_id} :: ConnectedCameraID -> {connected_camera_id}")
    return {"message": "Connected camera deleted successfully", "id": connected_camera_id}


# ---------------------------------------------------------------------------
# Standalone Trigger Config library - create/manage configs independently of
# any connected camera, then reference them by trigger_config_id when creating
# connected cameras.
# ---------------------------------------------------------------------------

@trigger_config_router.get("")
def list_trigger_configs(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List every trigger config in the library (used to populate 'reuse existing config' pickers)."""
    _require_creator(current_user)

    configs = crud.get_trigger_configs(db)
    return {
        "count": len(configs),
        "trigger_configs": [_serialize_trigger_config(db, c) for c in configs],
    }


@trigger_config_router.post("", status_code=status.HTTP_201_CREATED)
def create_trigger_config_standalone(
    payload: TriggerConfigPayload,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a trigger config on its own, not tied to any connected camera yet."""
    _require_creator(current_user)

    config = crud.create_trigger_config(db, payload, current_user.username)
    db.commit()
    db.refresh(config)

    logger.info(f"Trigger Config Created (standalone) :: UserID -> {current_user.user_id} :: TriggerConfigID -> {config.id}")
    return _serialize_trigger_config(db, config)


@trigger_config_router.get("/{config_id}")
def get_trigger_config_standalone(
    config_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    _require_creator(current_user)

    config = crud.get_trigger_config(db, config_id)
    if not config:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trigger config not found")
    return _serialize_trigger_config(db, config)


@trigger_config_router.put("/{config_id}")
def update_trigger_config_standalone(
    config_id: int,
    payload: TriggerConfigPayload,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Direct edit of a config from the library. Since this isn't scoped to a single
    connected camera, there's no 'only this' option - it always edits in place, so
    every connected camera currently sharing this config picks up the change.
    """
    _require_creator(current_user)

    config = crud.get_trigger_config(db, config_id)
    if not config:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trigger config not found")

    crud.update_trigger_config_fields(db, config, payload, current_user.username)
    db.commit()
    db.refresh(config)

    logger.info(f"Trigger Config Updated (standalone) :: UserID -> {current_user.user_id} :: TriggerConfigID -> {config_id}")
    return _serialize_trigger_config(db, config)


@trigger_config_router.delete("/{config_id}")
def delete_trigger_config_standalone(
    config_id: int,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a config from the library. Blocked while it's still linked to any connected camera."""
    _require_creator(current_user)

    config = crud.get_trigger_config(db, config_id)
    if not config:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trigger config not found")

    in_use = crud.count_connected_cameras_using_config(db, config_id)
    if in_use > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot delete - still linked to {in_use} connected camera(s). Detach or delete them first."
        )

    crud.soft_delete_trigger_config(db, config, current_user.username)
    db.commit()

    logger.info(f"Trigger Config Deleted (standalone) :: UserID -> {current_user.user_id} :: TriggerConfigID -> {config_id}")
    return {"message": "Trigger config deleted successfully", "id": config_id}
