"""
Utility functions for Edge Box operations.
"""
import base64
import binascii
import re
from datetime import datetime
from pathlib import Path

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9_.-]+")
_DATA_URI_RE = re.compile(r"^data:image/(?P<ext>[a-zA-Z0-9.+-]+);base64,", re.IGNORECASE)

def sanitize_path_component(value: str) -> str:
    """Make a string safe to use as a single path segment or filename part."""
    cleaned = _UNSAFE_CHARS.sub("_", value.strip())
    return cleaned.strip("_.") or "unknown"

def build_proof_asset_path(
    media_root: str,
    location_name: str,
    device_id: str,
    vehicle_number: str,
    detection_time: datetime,
    extension: str,
    snapshot_tag: str = ""
) -> Path:
    """
    Build the on-disk path for a proof/evidence image:
    media/evidence/{location}/{date}/{device_id}/{vehicle_number}_{detection_time}[_{snapshot_tag}].{ext}

    snapshot_tag disambiguates multiple trigger-camera snapshots that belong to the
    same detection event (same vehicle_number + detection_time + device_id) so they
    don't overwrite each other on disk - pass the snapshot's triggerCameraId.
    """
    date_folder = detection_time.strftime("%Y-%m-%d")
    filename_ts = detection_time.strftime("%Y%m%d_%H%M%S")
    safe_location = sanitize_path_component(location_name)
    safe_device_id = sanitize_path_component(device_id)
    safe_vehicle_number = sanitize_path_component(vehicle_number.upper())
    ext = extension.lower().lstrip(".") or "jpg"

    directory = Path(media_root) / "evidence" / safe_location / date_folder / safe_device_id
    if snapshot_tag:
        safe_tag = sanitize_path_component(str(snapshot_tag))
        filename = f"{safe_vehicle_number}_{filename_ts}_{safe_tag}.{ext}"
    else:
        filename = f"{safe_vehicle_number}_{filename_ts}.{ext}"
    return directory / filename

def decode_base64_image(data: str) -> tuple:
    """
    Decode a base64-encoded image string into (raw_bytes, extension).

    Accepts either a raw base64 string or a data URI (data:image/jpeg;base64,...),
    in which case the extension is taken from the URI's declared mime subtype.
    Defaults to "jpg" when no extension can be determined - edge box snapshots
    carry no separate content-type header.
    """
    ext = "jpg"
    match = _DATA_URI_RE.match(data or "")
    if match:
        ext = match.group("ext").lower()
        if ext == "jpeg":
            ext = "jpg"
        data = data[match.end():]
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Invalid base64 image data: {exc}") from exc
    if not raw:
        raise ValueError("Decoded image data is empty")
    return raw, ext

def build_additional_features(camera) -> list:
    """
    Build the box-config "additionalFeatures" block for a primary camera from its
    connected devices (MstConnectedCamera) and their linked trigger configs
    (MstTriggerConfig). One feature entry per distinct trigger_config shared by
    1+ connected devices. Devices with no trigger config mapped yet still appear,
    with medium defaulted to "camera" and everything else blank.

    The config for trigger_through is NOT split into fixed api_config/mqtt_config
    fields - trigger_through is a dynamic, open-ended string (api, mqtt, and
    whatever gets added later without a backend change), so its config is keyed
    dynamically as f"{trigger_through}_config" and holds MstTriggerConfig.trigger_config
    as-is. No trigger_through means no config key at all for that entry.
    """
    groups: dict = {}
    for cc in camera.connected_cameras:
        if cc.is_deleted or cc.disabled:
            continue
        groups.setdefault(cc.trigger_config_id, []).append(cc)

    features = []
    for connected_list in groups.values():
        tc = connected_list[0].trigger_config

        medium = (tc.medium if tc else None) or "camera"
        enabled = bool(tc.enabled) if tc else False
        condition = (tc.condition if tc else None) or {}
        trigger_via = (tc.trigger_via if tc else None) or ""
        tc_payload = (tc.trigger_config if tc else None) or {}

        camera_configs = [
            {
                "id": cc.id,
                "user_name": cc.user_name or "",
                "password": cc.password or "",
                "camera_ip_add": cc.ip_address or "",
                "port": cc.port or 554,
                "rtsp_path": cc.rtsp_path or "",
            }
            for cc in connected_list
        ]

        feature = {
            "medium": medium,
            "enabled": enabled,
            "conditon": condition,
            "trigger_through": trigger_via,
        }
        if trigger_via:
            feature[f"{trigger_via}_config"] = tc_payload
        feature["camera_configs"] = camera_configs

        features.append(feature)

    return features
