"""
Pydantic schemas for connected-camera (additional feature) management.
"""
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, validator


class ApplyScope(str, Enum):
    """
    Controls how a trigger-config edit is applied when the config row
    is shared by multiple connected cameras.
    - only_this: detach this connected camera onto its own cloned config row, then edit the clone.
    - shared: edit the config row in place, affecting every connected camera that shares it.
    """
    only_this = "only_this"
    shared = "shared"


class TriggerConfigPayload(BaseModel):
    """Full trigger config, used when creating a new (dedicated or shared) config."""
    config_name: Optional[str] = None
    medium: str
    enabled: bool = False
    condition: Optional[Dict[str, Any]] = None
    trigger_via: Optional[str] = None
    trigger_config: Optional[Dict[str, Any]] = None

    @validator('medium')
    def validate_medium(cls, v):
        if not v or not v.strip():
            raise ValueError('medium cannot be empty')
        return v


class TriggerConfigUpdate(BaseModel):
    """Partial trigger config update, applied via a connected camera with a scope."""
    config_name: Optional[str] = None
    medium: Optional[str] = None
    enabled: Optional[bool] = None
    condition: Optional[Dict[str, Any]] = None
    trigger_via: Optional[str] = None
    trigger_config: Optional[Dict[str, Any]] = None
    apply_scope: ApplyScope = ApplyScope.only_this


class ConnectedCameraDevice(BaseModel):
    """Physical/connection details of a device linked to a primary camera."""
    user_name: Optional[str] = None
    password: Optional[str] = None
    ip_address: Optional[str] = None
    port: Optional[int] = None
    rtsp_path: Optional[str] = None
    extra_data: Optional[Dict[str, Any]] = None
    # Per-device on/off switch for the linked trigger config. None = default True on create,
    # or "leave unchanged" on update. Independent of the shared TriggerConfig.enabled.
    trigger_enabled: Optional[bool] = None


class ConnectedCameraCreate(ConnectedCameraDevice):
    """
    Create one connected camera under a primary camera.
    trigger_config_id may only reference an EXISTING config from the Trigger Config
    Library - this endpoint never creates a new trigger config. If trigger_enabled
    is true (the default), trigger_config_id is required.
    """
    trigger_config_id: Optional[int] = None


class BulkConnectedCameraCreate(BaseModel):
    """
    Create multiple connected cameras under a primary camera that all map to the
    SAME existing trigger_config_id (Case 1 / the shared part of Case 3). Required
    if any device in the batch has trigger_enabled true (the default).
    """
    trigger_config_id: Optional[int] = None
    devices: List[ConnectedCameraDevice]

    @validator('devices')
    def validate_devices_not_empty(cls, v):
        if not v:
            raise ValueError('devices list cannot be empty')
        return v


class ConnectedCameraUpdate(ConnectedCameraDevice):
    """
    Update connection details of an existing connected camera, and/or re-point it to a
    different existing trigger_config_id (or clear the mapping by sending null). Never
    edits the trigger config's own content, and never creates a new one.
    """
    disabled: Optional[bool] = None
    trigger_config_id: Optional[int] = None


class TriggerConfigResponse(BaseModel):
    id: int
    config_name: Optional[str]
    medium: str
    enabled: bool
    condition: Optional[Dict[str, Any]]
    trigger_via: Optional[str]
    trigger_config: Optional[Dict[str, Any]]
    shared_by_count: int


class ConnectedCameraResponse(BaseModel):
    id: int
    camera_id: int
    user_name: Optional[str]
    ip_address: Optional[str]
    port: Optional[int]
    rtsp_path: Optional[str]
    extra_data: Optional[Dict[str, Any]]
    disabled: bool
    trigger_enabled: bool
    # trigger_enabled AND trigger_config.enabled - whether this device's trigger actually fires right now.
    effective_enabled: bool
    trigger_config: Optional[TriggerConfigResponse]
