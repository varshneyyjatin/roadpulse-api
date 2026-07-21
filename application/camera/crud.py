"""
CRUD operations for connected-camera (additional feature) management.
"""
from datetime import datetime
from typing import List, Optional
from sqlalchemy.orm import Session
from application.database.models.camera import MstCamera
from application.database.models.location import MstLocation
from application.database.models.checkpoint import MstCheckpoint
from application.database.models.trigger_config import MstTriggerConfig
from application.database.models.connected_camera import MstConnectedCamera


def get_checkpoint_with_company(db: Session, checkpoint_id: int):
    """Get a checkpoint along with its owning company_id (via location)."""
    return db.query(
        MstCheckpoint.checkpoint_id,
        MstLocation.company_id
    ).join(
        MstLocation, MstCheckpoint.location_id == MstLocation.location_id
    ).filter(
        MstCheckpoint.checkpoint_id == checkpoint_id,
        MstCheckpoint.is_deleted == False
    ).first()


def get_cameras_by_checkpoint(db: Session, checkpoint_id: int) -> List[MstCamera]:
    """List active cameras mapped to a checkpoint."""
    return db.query(MstCamera).filter(
        MstCamera.checkpoint_id == checkpoint_id,
        MstCamera.is_deleted == False
    ).order_by(MstCamera.camera_name).all()


def get_camera_with_company(db: Session, camera_id: int):
    """Get a camera along with its owning company_id (via location).

    Uses an outer join so a camera is still found (existence check) even if its
    location link can't be resolved - company_id just comes back None in that case.
    """
    return db.query(
        MstCamera.camera_id,
        MstLocation.company_id
    ).outerjoin(
        MstLocation, MstCamera.location_id == MstLocation.location_id
    ).filter(
        MstCamera.camera_id == camera_id,
        MstCamera.is_deleted == False
    ).first()


def get_camera_detail(db: Session, camera_id: int):
    """Get a camera with its location/checkpoint names, for the details card."""
    return db.query(
        MstCamera, MstLocation.location_name, MstCheckpoint.name.label("checkpoint_name")
    ).outerjoin(
        MstLocation, MstCamera.location_id == MstLocation.location_id
    ).outerjoin(
        MstCheckpoint, MstCamera.checkpoint_id == MstCheckpoint.checkpoint_id
    ).filter(
        MstCamera.camera_id == camera_id,
        MstCamera.is_deleted == False
    ).first()


def get_connected_camera(db: Session, connected_camera_id: int) -> Optional[MstConnectedCamera]:
    return db.query(MstConnectedCamera).filter(
        MstConnectedCamera.id == connected_camera_id,
        MstConnectedCamera.is_deleted == False
    ).first()


def get_connected_cameras_by_camera(db: Session, camera_id: int) -> List[MstConnectedCamera]:
    return db.query(MstConnectedCamera).filter(
        MstConnectedCamera.camera_id == camera_id,
        MstConnectedCamera.is_deleted == False
    ).order_by(MstConnectedCamera.id).all()


def count_connected_cameras_using_config(db: Session, trigger_config_id: int) -> int:
    return db.query(MstConnectedCamera).filter(
        MstConnectedCamera.trigger_config_id == trigger_config_id,
        MstConnectedCamera.is_deleted == False
    ).count()


def create_trigger_config(db: Session, payload, created_by: str) -> MstTriggerConfig:
    config = MstTriggerConfig(
        config_name=payload.config_name,
        medium=payload.medium,
        enabled=payload.enabled,
        condition=payload.condition,
        trigger_via=payload.trigger_via,
        trigger_config=payload.trigger_config,
        created_by=created_by,
        updated_by=created_by
    )
    db.add(config)
    db.flush()
    return config


def create_connected_camera(
    db: Session,
    camera_id: int,
    device,
    trigger_config_id: Optional[int],
    created_by: str
) -> MstConnectedCamera:
    connected_camera = MstConnectedCamera(
        camera_id=camera_id,
        trigger_config_id=trigger_config_id,
        user_name=device.user_name,
        password=device.password,
        ip_address=device.ip_address,
        port=device.port,
        rtsp_path=device.rtsp_path,
        extra_data=device.extra_data,
        trigger_enabled=device.trigger_enabled if device.trigger_enabled is not None else True,
        created_by=created_by,
        updated_by=created_by
    )
    db.add(connected_camera)
    db.flush()
    return connected_camera


def bulk_create_connected_cameras(
    db: Session,
    camera_id: int,
    trigger_config_id: Optional[int],
    devices: List,
    created_by: str
) -> List[MstConnectedCamera]:
    """Create one connected camera per device, all mapped to the same existing trigger_config_id (if given)."""
    connected_cameras = []
    for device in devices:
        connected_cameras.append(
            create_connected_camera(db, camera_id, device, trigger_config_id, created_by)
        )
    return connected_cameras


def update_connected_camera_device(
    db: Session,
    connected_camera: MstConnectedCamera,
    payload,
    updated_by: str
) -> MstConnectedCamera:
    """
    Update connection details and/or re-point trigger_config_id (not the config's own content).
    trigger_config_id is special-cased so it can be explicitly cleared (set to null) - the other
    fields treat null as "leave unchanged" (exclude_unset isn't used for them since none of them
    have a legitimate reason to be cleared back to null via this endpoint).
    """
    for field in ("user_name", "password", "ip_address", "port", "rtsp_path", "extra_data", "disabled", "trigger_enabled"):
        value = getattr(payload, field, None)
        if value is not None:
            setattr(connected_camera, field, value)

    update_data = payload.dict(exclude_unset=True)
    if "trigger_config_id" in update_data:
        connected_camera.trigger_config_id = update_data["trigger_config_id"]

    connected_camera.updated_by = updated_by
    return connected_camera


def update_trigger_config_scoped(
    db: Session,
    connected_camera: MstConnectedCamera,
    payload,
    updated_by: str
) -> MstTriggerConfig:
    """
    Update the trigger config attached to a connected camera, respecting apply_scope.

    - If the connected camera has no config yet, a new one is created for it.
    - If apply_scope='shared', the referenced config row is edited in place, so every
      connected camera sharing it picks up the change.
    - If apply_scope='only_this', and the config is shared by more than one connected
      camera, the config row is cloned first, this connected camera is re-pointed to
      the clone, and the edit is applied only to the clone - siblings stay untouched.
      If it's already exclusive to this connected camera, it's edited in place (no
      need to clone).
    """
    update_fields = payload.dict(exclude={"apply_scope"}, exclude_unset=True)

    existing_config = connected_camera.trigger_config

    if existing_config is None:
        new_config = MstTriggerConfig(
            config_name=update_fields.get("config_name"),
            medium=update_fields.get("medium"),
            enabled=update_fields.get("enabled", False),
            condition=update_fields.get("condition"),
            trigger_via=update_fields.get("trigger_via"),
            trigger_config=update_fields.get("trigger_config"),
            created_by=updated_by,
            updated_by=updated_by
        )
        db.add(new_config)
        db.flush()
        connected_camera.trigger_config_id = new_config.id
        connected_camera.updated_by = updated_by
        return new_config

    if payload.apply_scope.value == "shared":
        for field, value in update_fields.items():
            setattr(existing_config, field, value)
        existing_config.updated_by = updated_by
        return existing_config

    # apply_scope == 'only_this'
    sharers = count_connected_cameras_using_config(db, existing_config.id)
    if sharers <= 1:
        for field, value in update_fields.items():
            setattr(existing_config, field, value)
        existing_config.updated_by = updated_by
        return existing_config

    cloned_config = MstTriggerConfig(
        config_name=existing_config.config_name,
        medium=existing_config.medium,
        enabled=existing_config.enabled,
        condition=existing_config.condition,
        trigger_via=existing_config.trigger_via,
        trigger_config=existing_config.trigger_config,
        created_by=updated_by,
        updated_by=updated_by
    )
    db.add(cloned_config)
    db.flush()

    for field, value in update_fields.items():
        setattr(cloned_config, field, value)

    connected_camera.trigger_config_id = cloned_config.id
    connected_camera.updated_by = updated_by
    return cloned_config


def soft_delete_connected_camera(db: Session, connected_camera: MstConnectedCamera, deleted_by: str) -> None:
    connected_camera.is_deleted = True
    connected_camera.deleted_by = deleted_by
    connected_camera.deleted_at = datetime.utcnow()


def get_trigger_configs(db: Session) -> List[MstTriggerConfig]:
    """List all trigger configs (the standalone library), newest first."""
    return db.query(MstTriggerConfig).filter(
        MstTriggerConfig.is_deleted == False
    ).order_by(MstTriggerConfig.id.desc()).all()


def get_trigger_config(db: Session, config_id: int) -> Optional[MstTriggerConfig]:
    return db.query(MstTriggerConfig).filter(
        MstTriggerConfig.id == config_id,
        MstTriggerConfig.is_deleted == False
    ).first()


def update_trigger_config_fields(db: Session, config: MstTriggerConfig, payload, updated_by: str) -> MstTriggerConfig:
    """Direct in-place edit of a standalone trigger config (affects every connected camera sharing it)."""
    config.config_name = payload.config_name
    config.medium = payload.medium
    config.enabled = payload.enabled
    config.condition = payload.condition
    config.trigger_via = payload.trigger_via
    config.trigger_config = payload.trigger_config
    config.updated_by = updated_by
    return config


def soft_delete_trigger_config(db: Session, config: MstTriggerConfig, deleted_by: str) -> None:
    config.is_deleted = True
    config.deleted_by = deleted_by
    config.deleted_at = datetime.utcnow()
