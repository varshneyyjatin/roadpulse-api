"""
CRUD operations for dashboard.
"""
from typing import List, Optional, Dict
from datetime import date, datetime, timedelta
from sqlalchemy.orm import Session
from application.database.models.transactions.vehicle_log import TrnVehicleLog
from application.database.models.vehicle import MstVehicle
from application.database.models.checkpoint import MstCheckpoint
from application.database.models.location import MstLocation
from application.database.models.watchlist import MstWatchlist
from application.database.models.camera import MstCamera
from application.database.models.connected_camera import MstConnectedCamera
from application.database.models.transactions.proof_asset import TrnProofAsset
from sqlalchemy import func


def _latest_detection_time():
    """
    Latest detection moment: last_seen (updated with latest_data) or timestamp fallback.
    """
    return func.coalesce(TrnVehicleLog.last_seen, TrnVehicleLog.timestamp)


def _empty_summary_counts(location_ids: List[int] | None = None) -> Dict:
    total_locations = len(location_ids) if location_ids else 0
    return {
        "total_vehicles": 0,
        "total_locations": total_locations,
        "total_cameras": 0,
        "blacklisted_vehicle_count": 0,
        "multiple_detections_count": 0,
        "approaching_count": 0,
        "departing_count": 0,
    }


def _vehicle_logs_access_query(
    db: Session,
    company_id: int,
    checkpoint_ids: List[int] | None = None,
    start_date=None,
    end_date=None,
):
    """
    Base vehicle-log query aligned with get_vehicle_logs_with_blacklist access rules.
    Returns None when checkpoint_ids is an empty list (no access).
    """
    from sqlalchemy import and_, cast, Integer, text

    if checkpoint_ids is not None and len(checkpoint_ids) == 0:
        return None

    filters: list = []
    _apply_last_seen_date_filters(filters, start_date, end_date)

    query = (
        db.query(TrnVehicleLog)
        .join(MstVehicle, TrnVehicleLog.vehicle_id == MstVehicle.vehicle_id)
        .outerjoin(
            MstCheckpoint,
            MstCheckpoint.checkpoint_id
            == cast(TrnVehicleLog.latest_data.op("->>")(text("'checkpoint_id'")), Integer),
        )
        .outerjoin(MstLocation, MstCheckpoint.location_id == MstLocation.location_id)
        .outerjoin(
            MstWatchlist,
            and_(
                TrnVehicleLog.vehicle_id == MstWatchlist.vehicle_id,
                MstWatchlist.company_id == company_id,
                MstWatchlist.is_deleted == False,
                MstWatchlist.disabled == False,
            ),
        )
    )

    if filters:
        query = query.filter(and_(*filters))

    if checkpoint_ids is not None:
        query = query.filter(MstCheckpoint.checkpoint_id.in_(checkpoint_ids))

    return query


def _apply_last_seen_date_filters(
    filters: list,
    start_date=None,
    end_date=None,
) -> None:
    """
    Filter by latest detection time (last_seen), not first-seen timestamp alone.

    Edge updates last_seen whenever latest_data is written.
    coalesce(last_seen, timestamp) covers legacy rows where last_seen is null.
    """
    latest_time = _latest_detection_time()
    if start_date:
        if isinstance(start_date, date) and not isinstance(start_date, datetime):
            start_datetime = datetime.combine(start_date, datetime.min.time())
        else:
            start_datetime = start_date
        filters.append(latest_time >= start_datetime)
    if end_date:
        if isinstance(end_date, date) and not isinstance(end_date, datetime):
            end_datetime = datetime.combine(end_date + timedelta(days=1), datetime.min.time())
            filters.append(latest_time < end_datetime)
        else:
            filters.append(latest_time < end_date)


def get_vehicle_logs_by_locations_checkpoints(
    db: Session,
    location_ids: List[int] = None,
    checkpoint_ids: List[int] = None,
    start_date = None,
    end_date = None
):
    """
    Get vehicle logs filtered by locations, checkpoints, and date/datetime range.
    
    Args:
        db: Database session
        location_ids: List of location IDs (None means all)
        checkpoint_ids: List of checkpoint IDs (None means all)
        start_date: Start date or datetime for filtering (None means no start limit)
        end_date: End date or datetime for filtering (None means no end limit)
        
    Returns:
        List of vehicle logs with related data
    """
    query = db.query(
        TrnVehicleLog.log_id,
        TrnVehicleLog.vehicle_id,
        TrnVehicleLog.location_id,
        TrnVehicleLog.timestamp,
        TrnVehicleLog.first_seen,
        TrnVehicleLog.last_seen,
        TrnVehicleLog.latest_data,
        TrnVehicleLog.history_data,
        MstVehicle.plate_number,
        MstLocation.location_name
    ).join(
        MstVehicle, TrnVehicleLog.vehicle_id == MstVehicle.vehicle_id
    ).outerjoin(
        MstLocation, TrnVehicleLog.location_id == MstLocation.location_id
    )
    
    # Filter by locations if provided
    if location_ids is not None:
        query = query.filter(TrnVehicleLog.location_id.in_(location_ids))
    
    date_filters: list = []
    _apply_last_seen_date_filters(date_filters, start_date, end_date)
    if date_filters:
        from sqlalchemy import and_
        query = query.filter(and_(*date_filters))

    query = query.order_by(_latest_detection_time().desc().nullslast())

    return query.all()


def get_vehicle_logs_with_blacklist(
    db: Session,
    company_id: int,
    location_ids: List[int] = None,
    checkpoint_ids: List[int] = None,
    start_date = None,
    end_date = None,
    is_blacklisted: Optional[bool] = None,
    is_whitelisted: Optional[bool] = None,
    plate_number: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
    page_size: int = 50
):
    """
    HIGHLY OPTIMIZED: Get vehicle logs with blacklist status in single query.
    
    Args:
        db: Database session
        company_id: Company ID for blacklist check
        location_ids: List of location IDs (None means all)
        checkpoint_ids: List of checkpoint IDs (None means all)
        start_date: Start date or datetime for filtering (None means no start limit)
        end_date: End date or datetime for filtering (None means no end limit)
        is_blacklisted: Filter by blacklisted status (None means all)
        is_whitelisted: Filter by whitelisted status (None means all)
        plate_number: Filter by vehicle plate number (None means all)
        page: Page number (starts from 1)
        page_size: Number of records per page
        
    Returns:
        List of vehicle logs with blacklist status
    """
    from sqlalchemy import and_
    
    # Build filter conditions
    filters = []
    
    # NOTE: We will filter by checkpoint's location (from latest_data), not TrnVehicleLog.location_id
    # TrnVehicleLog.location_id is the first detection location, not the latest
    # Location filtering will be done via checkpoint_ids parameter
    
    _apply_last_seen_date_filters(filters, start_date, end_date)

    # Single optimized query with all joins
    from sqlalchemy import cast, Integer, text
    
    query = db.query(
        TrnVehicleLog.log_id,
        TrnVehicleLog.vehicle_id,
        TrnVehicleLog.location_id,
        TrnVehicleLog.timestamp,
        TrnVehicleLog.first_seen,
        TrnVehicleLog.last_seen,
        TrnVehicleLog.latest_data,
        TrnVehicleLog.history_data,
        TrnVehicleLog.is_revised,
        TrnVehicleLog.revised_data,
        MstVehicle.plate_number,
        MstLocation.location_name,
        MstCheckpoint.checkpoint_id,
        MstCheckpoint.name.label("checkpoint_name"),
        MstWatchlist.is_blacklisted,
        MstWatchlist.is_whitelisted
    ).join(
        MstVehicle, TrnVehicleLog.vehicle_id == MstVehicle.vehicle_id
    ).outerjoin(
        MstCheckpoint,
        MstCheckpoint.checkpoint_id == cast(TrnVehicleLog.latest_data.op('->>')(text("'checkpoint_id'")), Integer)
    ).outerjoin(
        MstLocation, MstCheckpoint.location_id == MstLocation.location_id
    ).outerjoin(
        MstWatchlist,
        and_(
            TrnVehicleLog.vehicle_id == MstWatchlist.vehicle_id,
            MstWatchlist.company_id == company_id,
            MstWatchlist.is_deleted == False,
            MstWatchlist.disabled == False
        )
    )
    
    # Apply plate number filter if provided
    if plate_number:
        plate_number_upper = plate_number.strip().upper()
        filters.append(MstVehicle.plate_number == plate_number_upper)

    # Apply direction filter if provided (check root key AND nested Picture.Vehicle.DirectionName)
    if direction:
        from sqlalchemy import text as sa_text, or_
        _nested_dir = (
            TrnVehicleLog.latest_data
            .op("->")(sa_text("'Picture'"))
            .op("->")(sa_text("'Vehicle'"))
            .op("->>")(sa_text("'DirectionName'"))
        )
        filters.append(or_(
            TrnVehicleLog.latest_data.op("->>")(sa_text("'direction'")) == direction,
            func.lower(_nested_dir) == direction,
        ))

    # Apply all filters at once
    if filters:
        query = query.filter(and_(*filters))

    # IMPORTANT: Filter by checkpoint (which filters by latest location, not first location)
    if checkpoint_ids is not None:
        if len(checkpoint_ids) == 0:
            # Empty list means no access - return empty list
            return []
        # Filter by checkpoint_id from latest_data (via MstCheckpoint join)
        query = query.filter(MstCheckpoint.checkpoint_id.in_(checkpoint_ids))
    
    # Apply watchlist filters if provided
    if is_blacklisted is not None:
        if is_blacklisted:
            # Show only blacklisted vehicles
            query = query.filter(MstWatchlist.is_blacklisted == True)
        else:
            # Show only non-blacklisted vehicles (including those not in watchlist)
            query = query.filter(
                (MstWatchlist.is_blacklisted == False) | (MstWatchlist.is_blacklisted.is_(None))
            )
    
    if is_whitelisted is not None:
        if is_whitelisted:
            # Show only whitelisted vehicles
            query = query.filter(MstWatchlist.is_whitelisted == True)
        else:
            # Show only non-whitelisted vehicles (including those not in watchlist)
            query = query.filter(
                (MstWatchlist.is_whitelisted == False) | (MstWatchlist.is_whitelisted.is_(None))
            )
    
    # Calculate offset for pagination
    offset = (page - 1) * page_size
    
    query = (
        query.order_by(_latest_detection_time().desc().nullslast())
        .offset(offset)
        .limit(page_size)
    )
    
    return query.all()


def get_summary_counts(
    db: Session,
    company_id: int,
    location_ids: List[int] = None,
    checkpoint_ids: List[int] = None,
    start_date = None,
    end_date = None,
    today_only: bool = True
):
    """
    Get summary counts for dashboard or reports - HIGHLY OPTIMIZED.
    
    Args:
        db: Database session
        company_id: Company ID for blacklist count
        location_ids: List of location IDs assigned to user (None means all)
        checkpoint_ids: List of checkpoint IDs assigned to user (None means all)
        start_date: Start date or datetime for filtering vehicle logs
        end_date: End date or datetime for filtering vehicle logs
        today_only: Not used anymore, kept for compatibility
        
    Returns:
        Dict with:
        - total_vehicles: Unique vehicles in date range
        - total_locations: Total accessible locations (static)
        - total_cameras: Total accessible cameras (static)
        - blacklisted_vehicle_count: Blacklisted vehicles in date range
        - multiple_detections_count: Vehicles with multiple detections in date range
    """
    from sqlalchemy import func, and_

    base_query = _vehicle_logs_access_query(
        db,
        company_id=company_id,
        checkpoint_ids=checkpoint_ids,
        start_date=start_date,
        end_date=end_date,
    )
    if base_query is None:
        return _empty_summary_counts(location_ids)

    total_vehicles = (
        base_query.with_entities(func.count(func.distinct(TrnVehicleLog.vehicle_id))).scalar()
        or 0
    )

    blacklisted_count = (
        base_query.filter(MstWatchlist.is_blacklisted == True)
        .with_entities(func.count(func.distinct(TrnVehicleLog.vehicle_id)))
        .scalar()
        or 0
    )

    multiple_detections_count = (
        base_query.filter(func.json_array_length(TrnVehicleLog.history_data) > 1)
        .with_entities(func.count())
        .scalar()
        or 0
    )

    from sqlalchemy import text as sa_text, or_

    def _dir_condition(value: str):
        """Match direction stored at root key OR nested Picture.Vehicle.DirectionName."""
        nested = (
            TrnVehicleLog.latest_data
            .op("->")(sa_text("'Picture'"))
            .op("->")(sa_text("'Vehicle'"))
            .op("->>")(sa_text("'DirectionName'"))
        )
        return or_(
            TrnVehicleLog.latest_data.op("->>")(sa_text("'direction'")) == value,
            func.lower(nested) == value,
        )

    approaching_count = (
        base_query.filter(_dir_condition("in"))
        .with_entities(func.count())
        .scalar()
        or 0
    )

    departing_count = (
        base_query.filter(_dir_condition("out"))
        .with_entities(func.count())
        .scalar()
        or 0
    )

    # Total Locations - Simple count from list (no DB query)
    if location_ids is not None and len(location_ids) > 0:
        total_locations = len(location_ids)
    else:
        # Cache this or make it faster
        total_locations = db.query(func.count(MstLocation.location_id)).filter(
            MstLocation.is_deleted == False,
            MstLocation.disabled == False
        ).scalar() or 0
    
    # Total Cameras - Single optimized count
    if location_ids is not None:
        camera_filters = [MstCamera.is_deleted == False, MstCamera.disabled == False]
        camera_filters.append(MstCamera.location_id.in_(location_ids))
        total_cameras = db.query(func.count(MstCamera.camera_id)).filter(and_(*camera_filters)).scalar() or 0
    else:
        total_cameras = db.query(func.count(MstCamera.camera_id)).filter(
            MstCamera.is_deleted == False,
            MstCamera.disabled == False
        ).scalar() or 0
    
    return {
        "total_vehicles": total_vehicles,
        "total_locations": total_locations,
        "total_cameras": total_cameras,
        "blacklisted_vehicle_count": blacklisted_count,
        "multiple_detections_count": multiple_detections_count,
        "approaching_count": approaching_count,
        "departing_count": departing_count,
    }


def get_vehicle_logs_count(
    db: Session,
    company_id: int,
    location_ids: List[int] = None,
    checkpoint_ids: List[int] = None,
    start_date = None,
    end_date = None,
    is_blacklisted: Optional[bool] = None,
    is_whitelisted: Optional[bool] = None,
    plate_number: Optional[str] = None,
    direction: Optional[str] = None,
    expand_history: bool = False,
) -> int:
    """
    Get total count of vehicle logs matching the filters.
    When expand_history is True, counts history_data entries (one per detection)
    instead of log records - must match whatever get_vehicle_logs_with_blacklist_expanded
    would return, regardless of whether plate_number is also filtering the set.

    Args:
        db: Database session
        company_id: Company ID for blacklist check
        location_ids: List of location IDs (None means all)
        checkpoint_ids: List of checkpoint IDs (None means all)
        start_date: Start date or datetime for filtering (None means no start limit)
        end_date: End date or datetime for filtering (None means no end limit)
        is_blacklisted: Filter by blacklisted status (None means all)
        is_whitelisted: Filter by whitelisted status (None means all)
        plate_number: Filter by vehicle plate number (None means all)
        expand_history: Count history_data entries instead of log records

    Returns:
        Total count of matching records (history_data entries if expand_history, else log records)
    """
    if checkpoint_ids is not None and len(checkpoint_ids) == 0:
        return 0

    query = _vehicle_logs_access_query(
        db,
        company_id=company_id,
        checkpoint_ids=checkpoint_ids,
        start_date=start_date,
        end_date=end_date,
    )
    if query is None:
        return 0

    # Apply plate number filter if provided
    if plate_number:
        plate_number_upper = plate_number.strip().upper()
        query = query.filter(MstVehicle.plate_number == plate_number_upper)

    # Apply watchlist filters if provided
    if is_blacklisted is not None:
        if is_blacklisted:
            query = query.filter(MstWatchlist.is_blacklisted == True)
        else:
            query = query.filter(
                (MstWatchlist.is_blacklisted == False) | (MstWatchlist.is_blacklisted.is_(None))
            )
    
    if is_whitelisted is not None:
        if is_whitelisted:
            query = query.filter(MstWatchlist.is_whitelisted == True)
        else:
            query = query.filter(
                (MstWatchlist.is_whitelisted == False) | (MstWatchlist.is_whitelisted.is_(None))
            )

    if direction:
        from sqlalchemy import text as sa_text, or_
        _nested_dir = (
            TrnVehicleLog.latest_data
            .op("->")(sa_text("'Picture'"))
            .op("->")(sa_text("'Vehicle'"))
            .op("->>")(sa_text("'DirectionName'"))
        )
        query = query.filter(or_(
            TrnVehicleLog.latest_data.op("->>")(sa_text("'direction'")) == direction,
            func.lower(_nested_dir) == direction,
        ))

    # If expanding history, count history_data entries instead of log records
    if expand_history:
        logs = query.all()
        total_count = 0
        for log in logs:
            if log.history_data and len(log.history_data) > 0:
                # Count each history_data entry
                total_count += len(log.history_data)
            else:
                # If no history_data, count the log itself as 1 entry
                total_count += 1
        return total_count
    else:
        # Normal count of log records
        return query.count()


def get_vehicle_logs_with_blacklist_expanded(
    db: Session,
    company_id: int,
    location_ids: List[int] = None,
    checkpoint_ids: List[int] = None,
    start_date = None,
    end_date = None,
    is_blacklisted: Optional[bool] = None,
    is_whitelisted: Optional[bool] = None,
    plate_number: Optional[str] = None,
    direction: Optional[str] = None,
    page: int = 1,
    page_size: int = 50
):
    """
    Get vehicle logs with history_data expanded into separate rows (for plate number search).
    Applies pagination AFTER expanding history_data entries.
    
    OPTIMIZED: Fetches all matching logs in one query, then expands and paginates in memory.
    This is necessary because pagination must happen AFTER expansion when searching by plate_number.
    
    Args:
        db: Database session
        company_id: Company ID for blacklist check
        location_ids: List of location IDs (None means all)
        checkpoint_ids: List of checkpoint IDs (None means all)
        start_date: Start date or datetime for filtering (None means no start limit)
        end_date: End date or datetime for filtering (None means no end limit)
        is_blacklisted: Filter by blacklisted status (None means all)
        is_whitelisted: Filter by whitelisted status (None means all)
        plate_number: Filter by vehicle plate number (None means all)
        page: Page number (starts from 1)
        page_size: Number of records per page
        
    Returns:
        List of expanded history entries with pagination applied
    """
    from sqlalchemy import and_, cast, Integer, text
    
    if checkpoint_ids is not None and len(checkpoint_ids) == 0:
        return []

    access_query = _vehicle_logs_access_query(
        db,
        company_id=company_id,
        checkpoint_ids=checkpoint_ids,
        start_date=start_date,
        end_date=end_date,
    )
    if access_query is None:
        return []

    query = access_query.with_entities(
        TrnVehicleLog.log_id,
        TrnVehicleLog.vehicle_id,
        TrnVehicleLog.location_id,
        TrnVehicleLog.timestamp,
        TrnVehicleLog.first_seen,
        TrnVehicleLog.last_seen,
        TrnVehicleLog.latest_data,
        TrnVehicleLog.history_data,
        TrnVehicleLog.is_revised,
        TrnVehicleLog.revised_data,
        MstVehicle.plate_number,
        MstLocation.location_name,
        MstCheckpoint.checkpoint_id,
        MstCheckpoint.name.label("checkpoint_name"),
        MstWatchlist.is_blacklisted,
        MstWatchlist.is_whitelisted,
    )

    if plate_number:
        plate_number_upper = plate_number.strip().upper()
        query = query.filter(MstVehicle.plate_number == plate_number_upper)

    # Apply watchlist filters if provided
    if is_blacklisted is not None:
        if is_blacklisted:
            query = query.filter(MstWatchlist.is_blacklisted == True)
        else:
            query = query.filter(
                (MstWatchlist.is_blacklisted == False) | (MstWatchlist.is_blacklisted.is_(None))
            )
    
    if is_whitelisted is not None:
        if is_whitelisted:
            query = query.filter(MstWatchlist.is_whitelisted == True)
        else:
            query = query.filter(
                (MstWatchlist.is_whitelisted == False) | (MstWatchlist.is_whitelisted.is_(None))
            )

    if direction:
        from sqlalchemy import or_
        _nested_dir = (
            TrnVehicleLog.latest_data
            .op("->")(text("'Picture'"))
            .op("->")(text("'Vehicle'"))
            .op("->>")(text("'DirectionName'"))
        )
        query = query.filter(or_(
            TrnVehicleLog.latest_data.op("->>")(text("'direction'")) == direction,
            func.lower(_nested_dir) == direction,
        ))

    query = query.order_by(_latest_detection_time().desc().nullslast())
    logs = query.all()

    # Expand history_data into separate entries
    expanded_entries = []
    for log in logs:
        if log.history_data and len(log.history_data) > 0:
            # Sort history_data by timestamp in descending order (latest first)
            sorted_history = sorted(
                log.history_data,
                key=lambda x: x.get("Picture", {}).get("SnapInfo", {}).get("SnapTime", ""),
                reverse=True
            )
            
            for idx, entry in enumerate(sorted_history):
                expanded_entries.append({
                    "log": log,
                    "history_entry": entry,
                    "detection_number": idx + 1,
                    "total_detections": len(sorted_history)
                })
        else:
            # If no history_data, use latest_data as single entry
            expanded_entries.append({
                "log": log,
                "history_entry": log.latest_data if log.latest_data else {},
                "detection_number": 1,
                "total_detections": 1
            })
    
    # Apply pagination to expanded entries
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    paginated_entries = expanded_entries[start_idx:end_idx]
    
    return paginated_entries


def get_blacklisted_vehicles(db: Session, company_id: int) -> Dict[int, bool]:
    """
    Get blacklisted vehicles for a company.
    
    Args:
        db: Database session
        company_id: Company ID
        
    Returns:
        Dict mapping vehicle_id to is_blacklisted status
    """
    blacklist_entries = db.query(
        MstWatchlist.vehicle_id,
        MstWatchlist.is_blacklisted
    ).filter(
        MstWatchlist.company_id == company_id,
        MstWatchlist.is_deleted == False,
        MstWatchlist.disabled == False
    ).all()
    
    # Create a dict: vehicle_id -> is_blacklisted
    blacklist_map = {}
    for entry in blacklist_entries:
        blacklist_map[entry.vehicle_id] = entry.is_blacklisted if entry.is_blacklisted is not None else False

    return blacklist_map


def get_evidence_camera_map(db: Session, checkpoint_ids: set) -> Dict[int, int]:
    """
    Map camera_id -> checkpoint_id, restricted to cameras that have at least one
    active (trigger_enabled) connected camera. Only these cameras' proof assets
    are eligible to show up as "Evidence" on the dashboard.
    """
    if not checkpoint_ids:
        return {}

    rows = (
        db.query(MstCamera.camera_id, MstCamera.checkpoint_id)
        .join(MstConnectedCamera, MstConnectedCamera.camera_id == MstCamera.camera_id)
        .filter(
            MstCamera.checkpoint_id.in_(checkpoint_ids),
            MstCamera.is_deleted == False,
            MstConnectedCamera.trigger_enabled == True,
            MstConnectedCamera.is_deleted == False,
        )
        .distinct()
        .all()
    )
    return {camera_id: checkpoint_id for camera_id, checkpoint_id in rows}


def get_proof_assets_for_cameras(
    db: Session, camera_ids: List[int], vehicle_numbers: set
) -> List[TrnProofAsset]:
    """Fetch candidate proof assets for evidence matching (camera + vehicle_number narrowed, exact time matched in Python)."""
    if not camera_ids or not vehicle_numbers:
        return []

    return (
        db.query(TrnProofAsset)
        .filter(
            TrnProofAsset.camera_id.in_(camera_ids),
            TrnProofAsset.vehicle_number.in_(vehicle_numbers),
        )
        .all()
    )


def get_proof_asset_with_company(db: Session, proof_asset_id: int):
    """Fetch a proof asset along with the owning company_id (via its camera's location), for access checks."""
    return (
        db.query(TrnProofAsset, MstLocation.company_id)
        .join(MstCamera, TrnProofAsset.camera_id == MstCamera.camera_id)
        .join(MstLocation, MstCamera.location_id == MstLocation.location_id)
        .filter(TrnProofAsset.id == proof_asset_id)
        .first()
    )