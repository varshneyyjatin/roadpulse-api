"""
API routes for Edge Box configuration.
"""
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List
from datetime import datetime, timezone
from application.database.session import get_db
from application.edge.schemas import LocationSchema, CameraConfigSchema, CheckpointSchema, VehicleLookupRequest, EdgeBoxBlacklistInfoSchemaResponse, VehicleDetectionRequest, VehicleDetectionResponse, ProofAssetResponse, ProofAssetUploadRequest
from application.edge import crud
from application.edge.utils import build_proof_asset_path, decode_base64_image, build_additional_features
from application.helpers.logger import get_logger
from application.auth.utils import verify_basic_auth
from config import MEDIA_ROOT

logger = get_logger("edge")
router = APIRouter(prefix="/edge", tags=["EdgeBox"])

_DETECTION_TS_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f")

def _parse_detection_timestamp(value: str) -> datetime:
    """Parse edge payload timestamp into a timezone-naive datetime for DB columns."""
    for fmt in _DETECTION_TS_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"Invalid detection timestamp: {value!r}")

@router.get("/box-config", response_model=List[LocationSchema])
def get_company_details_by_mac(
    mac_address: str, 
    db: Session = Depends(get_db),
    username: str = Depends(verify_basic_auth)
):
    """
    Retrieve complete edge box configuration by MAC address.
    
    Returns company details, location information, checkpoints, and camera configurations
    required for edge box initialization and operation.
    """
    try:
        logger.info(f"Box Config Request :: MAC -> {mac_address} :: User -> {username}")
        
        # Validate compute box exists
        compute_box = crud.get_compute_box_by_mac(db, mac_address)
        if not compute_box:
            logger.error(f"Box Config Failed :: MAC -> {mac_address} :: Error -> Compute box not found")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="Compute box not found"
            )

        # Validate associated location
        location = crud.get_location_by_id(db, compute_box.location_id)
        if not location:
            logger.error(f"Box Config Failed :: MAC -> {mac_address} :: BoxID -> {compute_box.box_id} :: Error -> Location not found")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="Location not found"
            )

        # Validate company ownership
        company = crud.get_company_by_id(db, location.company_id)
        if not company:
            logger.error(f"Box Config Failed :: MAC -> {mac_address} :: LocationID -> {location.location_id} :: Error -> Company not found")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, 
                detail="Company not found"
            )

        # Fetch checkpoints with associated cameras
        checkpoints = crud.get_checkpoints_with_cameras(
            db, 
            location.location_id, 
            compute_box.box_id
        )
        
        if not checkpoints:
            logger.error(f"Box Config Failed :: MAC -> {mac_address} :: LocationID -> {location.location_id} :: Error -> No checkpoints found")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
                detail="Default checkpoint not found for this location"
            )

        # Build response structure
        checkpoints_list = []
        all_timestamps = [
            compute_box.updated_at,
            location.updated_at,
            company.updated_at
        ]

        # Process each checkpoint and its cameras
        for checkpoint in checkpoints:
            cameras = [
                camera for camera in checkpoint.cameras 
                if camera.box_id == compute_box.box_id
            ]
            
            all_timestamps.append(checkpoint.updated_at)
            
            # Build camera configuration list
            camera_list = [
                CameraConfigSchema(
                    camera_id=camera.camera_id,
                    device_id=camera.device_id,
                    compute_box_id=camera.box_id,
                    camera_ip_add=camera.ip_address or "",
                    box_ip_add=compute_box.ip_address or "",
                    rtsp_path=camera.rtsp_path,
                    roi=camera.roi,
                    loi=camera.loi,
                    camera_name=camera.camera_name or "",
                    user_name=camera.username,
                    password=camera.password_hash,
                    directions=camera.direction_config if camera.direction_enabled else None,
                    additionalFeatures=build_additional_features(camera),
                )
                for camera in cameras
            ]

            # Collect camera timestamps, plus their connected devices/trigger configs so
            # edge boxes are prompted to re-fetch config when additionalFeatures change too.
            all_timestamps.extend(camera.updated_at for camera in cameras)
            for camera in cameras:
                for cc in camera.connected_cameras:
                    if cc.is_deleted:
                        continue
                    all_timestamps.append(cc.updated_at)
                    if cc.trigger_config:
                        all_timestamps.append(cc.trigger_config.updated_at)

            # Include only checkpoints with active cameras
            if camera_list:
                checkpoints_list.append(
                    CheckpointSchema(
                        checkpoint_name=checkpoint.name,
                        direction=checkpoint.direction,
                        checkpoint_id=checkpoint.checkpoint_id,
                        camera_config=camera_list
                    )
                )

        # Determine most recent update timestamp
        valid_timestamps = (ts for ts in all_timestamps if ts is not None)
        latest_updated_at = max(
            valid_timestamps,
            default=datetime.now(timezone.utc)
        )

        # Construct final response
        response = LocationSchema(
            company_id=company.id,
            location_id=location.location_id,
            location_name=location.location_name,
            company_name=company.name,
            checkpoints=checkpoints_list,
            latest_updated_at=latest_updated_at
        )
        
        logger.info(
            f"Box Config Success :: MAC -> {mac_address} :: "
            f"Company -> {company.name} :: Location -> {location.location_name} :: "
            f"Checkpoints -> {len(checkpoints_list)} :: Cameras -> {sum(len(cp.camera_config) for cp in checkpoints_list)}"
        )
        
        return [response]
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Box Config Failed :: MAC -> {mac_address} :: Error -> {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error occurred"
        )

@router.post("/location/{device_id}")
def get_location_id(device_id: str, db: Session = Depends(get_db)):
    """
    Retrieve location and checkpoint information for a camera device.
    """
    from application.database.models.camera import MstCamera
    
    logger.info(f"Location Request :: DeviceID -> {device_id}")
    
    camera = db.query(MstCamera).filter(MstCamera.device_id == device_id).first()
    
    if not camera:
        logger.warning(f"Location Request Failed :: DeviceID -> {device_id} :: Reason -> Camera not found")
        raise HTTPException(status_code=404, detail="Camera not found")
    
    company_id = camera.location.company_id if camera.location else None
    
    logger.info(f"Location Request Success :: DeviceID -> {device_id} :: LocationID -> {camera.location_id} :: CheckpointID -> {camera.checkpoint_id} :: CompanyID -> {company_id}")
    
    return {
        "device_id": device_id,
        "location_id": camera.location_id,
        "checkpoint_id": camera.checkpoint_id,
        "company_id": company_id
    }

@router.post("/vehicle-detection", response_model=VehicleDetectionResponse)
async def vehicle_detection(payload: VehicleDetectionRequest, db: Session = Depends(get_db)):
    """
    Combined API for vehicle detection that handles:
    1. Vehicle creation/lookup
    2. Watchlist status check
    3. Vehicle log creation/update (per vehicle, location, and calendar day)
    4. Notification sending (if blacklisted/whitelisted)

    """
    from application.database.models.vehicle import MstVehicle
    from application.database.models.watchlist import MstWatchlist
    from application.database.models.transactions.vehicle_log import TrnVehicleLog
    from application.database.models.checkpoint import MstCheckpoint
    from application.database.models.location import MstLocation
    from application.notification.utils import (
        resolve_detection_alert_category,
        send_detection_alert,
    )
    from sqlalchemy.exc import SQLAlchemyError
    
    logger.info(f"Vehicle Detection :: PlateNumber -> {payload.plate_number} :: Timestamp -> {payload.timestamp}")
    logger.info(f"Vehicle Detection :: Full Payload -> {payload.model_dump()}")
    
    try:
        # Step 1: Get or create vehicle
        plate_number = payload.plate_number.strip().upper()
        vehicle = db.query(MstVehicle).filter(MstVehicle.plate_number == plate_number).first()
        
        if not vehicle:
            vehicle = MstVehicle(
                plate_number=plate_number,
                vehicle_type=payload.vehicle_type,
                disabled=False
            )
            db.add(vehicle)
            db.commit()
            db.refresh(vehicle)
            logger.info(f"Vehicle Created :: PlateNumber -> {plate_number} :: VehicleID -> {vehicle.vehicle_id}")
        else:
            logger.info(f"Vehicle Found :: PlateNumber -> {plate_number} :: VehicleID -> {vehicle.vehicle_id} :: VehicleType -> {vehicle.vehicle_type} :: Disabled -> {vehicle.disabled}")

        # Step 2: Check watchlist status
        watchlist_entry = db.query(MstWatchlist).filter(
            MstWatchlist.vehicle_id == vehicle.vehicle_id,
            MstWatchlist.is_deleted == False,
            MstWatchlist.disabled == False
        ).first()
        
        is_blacklisted = watchlist_entry.is_blacklisted if watchlist_entry else False
        is_whitelisted = watchlist_entry.is_whitelisted if watchlist_entry else False
        watchlist_id = watchlist_entry.id if watchlist_entry else None
        
        if watchlist_entry:
            logger.info(
                f"Watchlist Check :: VehicleID -> {vehicle.vehicle_id} :: WatchlistID -> {watchlist_id} "
                f":: Blacklisted -> {is_blacklisted} :: Whitelisted -> {is_whitelisted}"
            )
        else:
            logger.info(f"Watchlist Check :: VehicleID -> {vehicle.vehicle_id} :: No watchlist entry found")
        
        # Step 3: Create or update vehicle log (one row per vehicle + location + day)
        log_date = payload.timestamp.split(" ")[0]
        existing_log = (
            db.query(TrnVehicleLog)
            .filter(
                TrnVehicleLog.vehicle_id == vehicle.vehicle_id,
                TrnVehicleLog.location_id == payload.location_id,
                func.date(TrnVehicleLog.first_seen) == log_date
            )
            .first()
        )
        
        # Add checkpoint_id to data if provided
        data_with_checkpoint = payload.data.copy()
        if payload.checkpoint_id:
            data_with_checkpoint["checkpoint_id"] = payload.checkpoint_id

        # Extract direction from root-level or Picture.Vehicle.DirectionName, normalize to lowercase
        dir_raw = data_with_checkpoint.get("direction") or (
            data_with_checkpoint.get("Picture", {})
            .get("Vehicle", {})
            .get("DirectionName", "")
        )
        if dir_raw and isinstance(dir_raw, str):
            data_with_checkpoint["direction"] = dir_raw.strip().lower()
        
        detection_ts = _parse_detection_timestamp(payload.timestamp)

        if existing_log:
            # Update existing log
            existing_log.history_data.append(data_with_checkpoint)
            existing_log.latest_data = data_with_checkpoint
            existing_log.last_seen = detection_ts
            existing_log.updated_by = "system_generated"
            existing_log.updated_at = datetime.utcnow()
            
            db.commit()
            db.refresh(existing_log)
            
            logger.info(
                f"Vehicle Log Updated :: VehicleID -> {vehicle.vehicle_id} :: LogID -> {existing_log.log_id} "
                f":: FirstSeen -> {existing_log.first_seen} :: LastSeen -> {existing_log.last_seen} "
                f":: HistoryCount -> {len(existing_log.history_data)} :: LatestData -> {existing_log.latest_data}"
            )
            log_id = existing_log.log_id
            log_status = "updated"
        else:
            # Create new log
            new_log = TrnVehicleLog(
                vehicle_id=vehicle.vehicle_id,
                driver_id=payload.driver_id,
                location_id=payload.location_id,
                timestamp=detection_ts,
                first_seen=detection_ts,
                last_seen=detection_ts,
                history_data=[data_with_checkpoint],
                latest_data=data_with_checkpoint,
                created_by="system_generated",
                updated_by="system_generated"
            )
            db.add(new_log)
            db.commit()
            db.refresh(new_log)
            
            logger.info(
                f"Vehicle Log Created :: VehicleID -> {vehicle.vehicle_id} :: LogID -> {new_log.log_id} "
                f":: FirstSeen -> {new_log.first_seen} :: LastSeen -> {new_log.last_seen} "
                f":: LatestData -> {new_log.latest_data}"
            )
            log_id = new_log.log_id
            log_status = "created"
        
        # Step 4: Send notification (category + user preferences + access)
        notification_sent = False
        notification_count = None

        checkpoint_name = None
        company_id = None
        checkpoint_id_to_use = data_with_checkpoint.get("checkpoint_id") or payload.checkpoint_id

        if checkpoint_id_to_use:
            checkpoint = db.query(MstCheckpoint).filter(
                MstCheckpoint.checkpoint_id == checkpoint_id_to_use
            ).first()
            if checkpoint:
                checkpoint_name = checkpoint.name

        location = db.query(MstLocation).filter(
            MstLocation.location_id == payload.location_id
        ).first()

        location_name = None
        if location:
            company_id = location.company_id
            location_name = location.location_name

        if company_id:
            try:
                picture_data = data_with_checkpoint.get("Picture", {})
                vehicle_image = picture_data.get("VehiclePic", {}).get("Content")
                plate_image = picture_data.get("CutoutPic", {}).get("Content")

                alert_category = resolve_detection_alert_category(
                    is_blacklisted=is_blacklisted,
                    is_whitelisted=is_whitelisted,
                    has_watchlist_entry=watchlist_entry is not None,
                )

                notification_count = send_detection_alert(
                    db=db,
                    company_id=company_id,
                    location_id=payload.location_id,
                    location_name=location_name,
                    checkpoint_id=checkpoint_id_to_use,
                    checkpoint_name=checkpoint_name,
                    vehicle_id=vehicle.vehicle_id,
                    plate_number=vehicle.plate_number,
                    alert_category=alert_category,
                    is_blacklisted=is_blacklisted,
                    is_whitelisted=is_whitelisted,
                    timestamp=payload.timestamp,
                    vehicle_image=vehicle_image,
                    plate_image=plate_image,
                )
                notification_sent = notification_count > 0
                logger.info(
                    f"Notification Sent :: VehicleID -> {vehicle.vehicle_id} :: "
                    f"Category -> {alert_category} :: Count -> {notification_count}"
                )
            except Exception as e:
                logger.error(
                    f"Notification Failed :: VehicleID -> {vehicle.vehicle_id} :: Error -> {str(e)}"
                )
        
        # Return combined response
        response = VehicleDetectionResponse(
            vehicle_id=vehicle.vehicle_id,
            plate_number=vehicle.plate_number,
            vehicle_type=vehicle.vehicle_type,
            is_blacklisted=is_blacklisted,
            is_whitelisted=is_whitelisted,
            watchlist_id=watchlist_id,
            log_status=log_status,
            log_id=log_id,
            notification_sent=notification_sent,
            notification_count=notification_count
        )
        logger.info(f"Vehicle Detection :: Final Response -> {response.model_dump()}")
        return response
        
    except SQLAlchemyError as e:
        db.rollback()
        logger.error(f"Vehicle Detection Failed :: PlateNumber -> {payload.plate_number} :: Error -> {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    except Exception as e:
        db.rollback()
        logger.error(f"Vehicle Detection Failed :: PlateNumber -> {payload.plate_number} :: Error -> {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

@router.post("/proof-asset", response_model=ProofAssetResponse, status_code=status.HTTP_201_CREATED)
async def upload_proof_asset(
    payload: ProofAssetUploadRequest,
    db: Session = Depends(get_db),
    username: str = Depends(verify_basic_auth)
):
    """
    Upload proof/evidence images for a vehicle detection event.

    The edge box posts one JSON body per detection, carrying a snapshot from
    each trigger/connected camera that fired. Each snapshot's
    triggerCameraImage is handled one of two ways:
      - Valid base64 image data: decoded and saved to disk under
        media/evidence/{location}/{date}/{device_id}/{filename}.
      - Anything else (e.g. an already-known file path/reference): stored
        exactly as received, with no decode/disk-write attempt.
    Either way, all snapshots for the event are recorded together as one
    trn_proof_asset row, with asset_path holding a JSON list of
    {"id": triggerCameraId, "path": ...}.
    """
    cam_id = payload.camId
    vehicle_number = payload.plateNumber
    detection_time = payload.detectionTime

    logger.info(
        f"Proof Asset Upload :: CamID -> {cam_id} :: PlateNumber -> {vehicle_number} "
        f":: DetectionTime -> {detection_time} :: Snapshots -> {len(payload.triggerCameraSnapshots)} "
        f":: User -> {username}"
    )

    try:
        # camId from edge boxes is the primary camera's device_id string (e.g. "CAM-1-1"),
        # not the internal numeric camera_id PK - look it up accordingly.
        camera = crud.get_camera_by_device_id(db, cam_id.strip())
        if not camera:
            logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: Error -> Camera not found")
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")

        location = crud.get_location_by_id(db, camera.location_id)
        if not location:
            logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: LocationID -> {camera.location_id} :: Error -> Location not found")
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")

        try:
            detection_dt = _parse_detection_timestamp(detection_time)
        except ValueError as e:
            logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: Error -> {str(e)}")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

        if not payload.triggerCameraSnapshots:
            logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: Error -> No snapshots in payload")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="triggerCameraSnapshots cannot be empty")

        project_root = Path(MEDIA_ROOT).parent
        saved_assets = []

        for snapshot in payload.triggerCameraSnapshots:
            trigger_camera_id = snapshot.triggerCameraId

            # triggerCameraId is the MstConnectedCamera.id the box learned from box-config's
            # additionalFeatures.camera_configs[].id - resolve it best-effort for traceability;
            # a stale/unknown id doesn't block saving the evidence image itself.
            connected_camera = None
            try:
                connected_camera = crud.get_connected_camera_by_id(db, int(trigger_camera_id))
            except (TypeError, ValueError):
                pass
            if not connected_camera:
                logger.warning(
                    f"Proof Asset Upload :: CamID -> {cam_id} :: TriggerCameraID -> {trigger_camera_id} "
                    f":: Warning -> No matching connected camera found, saving image anyway"
                )

            try:
                image_bytes, extension = decode_base64_image(snapshot.triggerCameraImage)
            except ValueError as e:
                # Not valid base64 image data -- treat it as a raw path/reference
                # instead of image content, and store it exactly as received.
                # No decode, no disk write.
                logger.warning(
                    f"Proof Asset Upload :: CamID -> {cam_id} :: TriggerCameraID -> {trigger_camera_id} "
                    f":: Warning -> Not valid base64 ({str(e)}), saving raw value as-is -> {snapshot.triggerCameraImage}"
                )
                saved_assets.append({"id": trigger_camera_id, "path": snapshot.triggerCameraImage})
                continue

            file_path = build_proof_asset_path(
                media_root=MEDIA_ROOT,
                location_name=location.location_name,
                device_id=camera.device_id,
                vehicle_number=vehicle_number,
                detection_time=detection_dt,
                extension=extension,
                snapshot_tag=trigger_camera_id
            )

            try:
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_bytes(image_bytes)
            except OSError as e:
                logger.error(
                    f"Proof Asset Upload :: CamID -> {cam_id} :: TriggerCameraID -> {trigger_camera_id} "
                    f":: Error -> Could not save file: {str(e)}, skipping this snapshot"
                )
                continue

            # Store a portable path (forward slashes, relative to the project root, e.g. "media/evidence/...")
            relative_path = str(file_path.relative_to(project_root)).replace("\\", "/")
            saved_assets.append({"id": trigger_camera_id, "path": relative_path})

        if not saved_assets:
            logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: Error -> No snapshots could be saved")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No valid snapshots could be saved")

        proof_record = crud.create_proof_asset(
            db=db,
            camera_id=camera.camera_id,
            vehicle_number=vehicle_number.strip().upper(),
            detection_time=detection_dt,
            asset_path=saved_assets,
            created_by=username
        )

        logger.info(
            f"Proof Asset Upload Success :: CamID -> {cam_id} :: ProofAssetID -> {proof_record.id} "
            f":: SnapshotsSaved -> {len(saved_assets)}/{len(payload.triggerCameraSnapshots)}"
        )

        return ProofAssetResponse(
            id=proof_record.id,
            camera_id=proof_record.camera_id,
            vehicle_number=proof_record.vehicle_number,
            detection_time=proof_record.detection_time,
            asset_path=proof_record.asset_path
        )

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Proof Asset Upload Failed :: CamID -> {cam_id} :: Error -> {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal server error occurred")