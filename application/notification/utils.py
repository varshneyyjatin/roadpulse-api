"""Utility functions for notifications."""
from typing import Dict, Any, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from application.notification import crud
from application.helpers.logger import get_logger

logger = get_logger("notification_utils")

ALERT_CATEGORY_CONFIG: Dict[str, Dict[str, Any]] = {
    "blacklist": {
        "notification_type": "blacklist_alert",
        "priority": "high",
        "emoji": "🚨",
        "status_text": "Blacklisted",
        "action_text": "Please take immediate action",
    },
    "whitelist": {
        "notification_type": "whitelist_alert",
        "priority": "medium",
        "emoji": "✅",
        "status_text": "Whitelisted",
        "action_text": "Authorized vehicle entry",
    },
    "unlisted": {
        "notification_type": "unlisted_alert",
        "priority": "low",
        "emoji": "🚗",
        "status_text": "Unlisted",
        "action_text": "Vehicle detected at your location",
    },
}


def resolve_detection_alert_category(
    *,
    is_blacklisted: bool,
    is_whitelisted: bool,
    has_watchlist_entry: bool,
) -> str:
    if has_watchlist_entry and is_blacklisted:
        return "blacklist"
    if has_watchlist_entry and is_whitelisted:
        return "whitelist"
    return "unlisted"


def send_detection_alert(
    db: Session,
    company_id: int,
    location_id: int,
    vehicle_id: int,
    plate_number: str,
    alert_category: str,
    *,
    is_blacklisted: bool = False,
    is_whitelisted: bool = False,
    location_name: Optional[str] = None,
    checkpoint_id: Optional[int] = None,
    checkpoint_name: Optional[str] = None,
    timestamp: Optional[str] = None,
    vehicle_image: Optional[str] = None,
    plate_image: Optional[str] = None,
) -> int:
    """
    Send a vehicle detection alert to users with location/checkpoint access
    who opted in to this alert category.
    """
    if alert_category not in ALERT_CATEGORY_CONFIG:
        logger.warning(f"Unknown alert category :: {alert_category}")
        return 0

    access_user_ids = crud.get_users_with_detection_access(
        db=db,
        company_id=company_id,
        location_id=location_id,
        checkpoint_id=checkpoint_id,
    )
    user_ids = crud.filter_users_by_alert_preferences(
        db, access_user_ids, alert_category
    )

    if not user_ids:
        logger.info(
            f"Detection Alert Skipped :: Category -> {alert_category} :: "
            f"LocationID -> {location_id} :: Reason -> No eligible users"
        )
        return 0

    cfg = ALERT_CATEGORY_CONFIG[alert_category]
    title = f"{cfg['emoji']} {cfg['status_text']} Vehicle Alert"

    message_parts = [f"{cfg['status_text']} vehicle {plate_number} has been detected"]
    if checkpoint_name:
        message_parts.append(f"at {checkpoint_name}")
    if timestamp:
        try:
            dt = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
            formatted_time = dt.strftime("%I:%M %p on %B %d, %Y")
            message_parts.append(f"on {formatted_time}")
        except ValueError:
            message_parts.append(f"at {timestamp}")
    message = " ".join(message_parts) + f". {cfg['action_text']}."

    context_data = {
        "alert_category": alert_category,
        "vehicle_id": vehicle_id,
        "plate_number": plate_number,
        "location_id": location_id,
        "location_name": location_name,
        "checkpoint_id": checkpoint_id,
        "checkpoint_name": checkpoint_name,
        "timestamp": timestamp,
        "is_blacklisted": is_blacklisted,
        "is_whitelisted": is_whitelisted,
        "vehicle_image": vehicle_image,
        "plate_image": plate_image,
    }

    try:
        notification = crud.create_notification(
            db=db,
            user_id=None,
            company_id=company_id,
            location_id=location_id,
            notification_type=cfg["notification_type"],
            title=title,
            message=message,
            priority=cfg["priority"],
            context_data=context_data,
            expires_at=None,
            created_by="system",
        )

        notification_count = 0
        for uid in user_ids:
            try:
                crud.create_notification_tracker(
                    db=db,
                    notification_id=notification.notification_id,
                    user_id=uid,
                )
                notification_count += 1
            except Exception as e:
                logger.error(
                    f"Tracker Creation Failed :: UserID -> {uid} :: "
                    f"NotificationID -> {notification.notification_id} :: Error -> {str(e)}"
                )

        logger.info(
            f"Detection Alert Sent :: Category -> {alert_category} :: "
            f"PlateNumber -> {plate_number} :: UserCount -> {notification_count}"
        )
        return notification_count

    except Exception as e:
        logger.error(
            f"Detection Alert Failed :: Category -> {alert_category} :: "
            f"PlateNumber -> {plate_number} :: Error -> {str(e)}"
        )
        return 0


def send_watchlist_alert(
    db: Session,
    company_id: int,
    location_id: int,
    vehicle_id: int,
    plate_number: str,
    is_blacklisted: bool,
    is_whitelisted: bool,
    location_name: Optional[str] = None,
    checkpoint_id: Optional[int] = None,
    checkpoint_name: Optional[str] = None,
    timestamp: Optional[str] = None,
    vehicle_image: Optional[str] = None,
    plate_image: Optional[str] = None,
) -> int:
    """Backward-compatible wrapper; prefer send_detection_alert."""
    category = resolve_detection_alert_category(
        is_blacklisted=is_blacklisted,
        is_whitelisted=is_whitelisted,
        has_watchlist_entry=is_blacklisted or is_whitelisted,
    )
    return send_detection_alert(
        db=db,
        company_id=company_id,
        location_id=location_id,
        vehicle_id=vehicle_id,
        plate_number=plate_number,
        alert_category=category,
        is_blacklisted=is_blacklisted,
        is_whitelisted=is_whitelisted,
        location_name=location_name,
        checkpoint_id=checkpoint_id,
        checkpoint_name=checkpoint_name,
        timestamp=timestamp,
        vehicle_image=vehicle_image,
        plate_image=plate_image,
    )
