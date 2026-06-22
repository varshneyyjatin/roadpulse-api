"""CRUD operations for notifications."""
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func, cast, Integer, Text
from application.database.models.notification import MstNotification
from application.database.models.transactions.notification_tracker import TrnNotificationTracker
from application.database.models.transactions.access_control import TrnAccessControl
from application.database.models.user import MstUser
from application.database.models.transactions.user_notification_preferences import (
    TrnUserNotificationPreferences,
)

ALERT_CATEGORY_DEFAULTS = {
    "blacklist": True,
    "whitelist": True,
    "unlisted": False,
}

_CATEGORY_COLUMN = {
    "blacklist": TrnUserNotificationPreferences.alert_blacklist,
    "whitelist": TrnUserNotificationPreferences.alert_whitelist,
    "unlisted": TrnUserNotificationPreferences.alert_unlisted,
}


def get_or_create_notification_preferences(
    db: Session,
    user_id: int,
) -> TrnUserNotificationPreferences:
    prefs = (
        db.query(TrnUserNotificationPreferences)
        .filter(TrnUserNotificationPreferences.user_id == user_id)
        .first()
    )
    if prefs:
        return prefs

    prefs = TrnUserNotificationPreferences(
        user_id=user_id,
        alert_blacklist=True,
        alert_whitelist=True,
        alert_unlisted=False,
    )
    db.add(prefs)
    db.commit()
    db.refresh(prefs)
    return prefs


def update_notification_preferences(
    db: Session,
    user_id: int,
    *,
    alert_blacklist: bool,
    alert_whitelist: bool,
    alert_unlisted: bool,
) -> TrnUserNotificationPreferences:
    prefs = get_or_create_notification_preferences(db, user_id)
    prefs.alert_blacklist = alert_blacklist
    prefs.alert_whitelist = alert_whitelist
    prefs.alert_unlisted = alert_unlisted
    db.commit()
    db.refresh(prefs)
    return prefs


def filter_users_by_alert_preferences(
    db: Session,
    user_ids: List[int],
    alert_category: str,
) -> List[int]:
    """Keep only users who opted in to this alert category."""
    if not user_ids:
        return []

    if alert_category not in _CATEGORY_COLUMN:
        return []

    default_on = ALERT_CATEGORY_DEFAULTS[alert_category]
    rows = (
        db.query(
            TrnUserNotificationPreferences.user_id,
            _CATEGORY_COLUMN[alert_category],
        )
        .filter(TrnUserNotificationPreferences.user_id.in_(user_ids))
        .all()
    )
    enabled_map = {uid: enabled for uid, enabled in rows}

    return [uid for uid in user_ids if enabled_map.get(uid, default_on)]


def get_users_with_location_access(
    db: Session,
    company_id: int,
    location_id: int
) -> List[int]:
    """Deprecated: use get_users_with_detection_access."""
    return get_users_with_detection_access(
        db=db,
        company_id=company_id,
        location_id=location_id,
        checkpoint_id=None,
    )


def get_users_with_detection_access(
    db: Session,
    company_id: int,
    location_id: int,
    checkpoint_id: Optional[int] = None,
) -> List[int]:
    """
    User IDs who may see this detection on the dashboard (location + checkpoint access).
    """
    from application.dashboard.utils import (
        extract_accessible_locations_checkpoints,
        user_can_access_detection,
    )

    users = (
        db.query(MstUser.id, MstUser.role)
        .filter(
            MstUser.company_id == company_id,
            MstUser.disabled == False,
            MstUser.is_deleted == False,
        )
        .all()
    )

    eligible: set[int] = set()

    for user_id, role in users:
        if role == "creator":
            eligible.add(user_id)
            continue

        access_entries = (
            db.query(TrnAccessControl)
            .filter(
                TrnAccessControl.user_id == user_id,
                TrnAccessControl.disabled == False,
                TrnAccessControl.is_deleted == False,
            )
            .all()
        )
        scope = extract_accessible_locations_checkpoints(
            access_entries,
            db=db,
            company_id=company_id,
            role=role,
        )
        if user_can_access_detection(
            scope["location_ids"],
            scope["checkpoint_ids"],
            location_id,
            checkpoint_id,
        ):
            eligible.add(user_id)

    return list(eligible)


def create_notification(
    db: Session,
    user_id: Optional[int],
    company_id: Optional[int],
    location_id: Optional[int],
    notification_type: str,
    title: str,
    message: str,
    priority: str,
    context_data: Optional[Dict[str, Any]],
    expires_at: Optional[datetime],
    created_by: str
) -> MstNotification:
    """
    Create a new notification.
    
    Args:
        db: Database session
        user_id: Target user ID (None for broadcast)
        company_id: Company ID
        location_id: Location ID
        notification_type: Type of notification
        title: Notification title
        message: Notification message
        priority: Priority level
        context_data: Additional context data
        expires_at: Expiration timestamp
        created_by: Username who created
        
    Returns:
        Created notification object
    """
    notification = MstNotification(
        user_id=user_id,
        company_id=company_id,
        location_id=location_id,
        notification_type=notification_type,
        title=title,
        message=message,
        priority=priority,
        context_data=context_data,
        expires_at=expires_at,
        created_by=created_by,
        updated_by=created_by
    )
    
    db.add(notification)
    db.commit()
    db.refresh(notification)
    
    return notification


def create_notification_tracker(
    db: Session,
    notification_id: int,
    user_id: int
) -> TrnNotificationTracker:
    """
    Create a notification tracker entry for a user.
    
    Args:
        db: Database session
        notification_id: Notification ID
        user_id: User ID
        
    Returns:
        Created tracker object
    """
    tracker = TrnNotificationTracker(
        notification_id=notification_id,
        user_id=user_id,
        is_read=False
    )
    
    db.add(tracker)
    db.commit()
    db.refresh(tracker)
    
    return tracker


def get_user_notifications(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
    is_read: Optional[bool] = None,
    notification_type: Optional[str] = None,
    limit: int = 50
) -> List[tuple]:
    """
    Get notifications for a user with read status.
    
    Args:
        db: Database session
        user_id: User ID
        company_id: Company ID (None for all companies - creator only)
        is_read: Filter by read status (None for all)
        notification_type: Filter by notification type
        limit: Maximum number of results
        
    Returns:
        List of (notification, tracker) tuples
    """
    # Build base filters
    filters = [
        MstNotification.disabled == False,
        MstNotification.is_deleted == False,
        or_(
            MstNotification.expires_at.is_(None),
            MstNotification.expires_at > datetime.utcnow()
        ),
        or_(
            MstNotification.user_id == user_id,
            MstNotification.user_id.is_(None)
        )
    ]
    
    # Add company filter if specified (non-creator roles)
    if company_id is not None:
        filters.append(MstNotification.company_id == company_id)
    
    query = db.query(
        MstNotification,
        TrnNotificationTracker
    ).outerjoin(
        TrnNotificationTracker,
        and_(
            MstNotification.notification_id == TrnNotificationTracker.notification_id,
            TrnNotificationTracker.user_id == user_id
        )
    ).filter(and_(*filters))
    
    # Filter by read status
    if is_read is not None:
        if is_read:
            query = query.filter(TrnNotificationTracker.is_read == True)
        else:
            query = query.filter(
                or_(
                    TrnNotificationTracker.is_read == False,
                    TrnNotificationTracker.is_read.is_(None)
                )
            )
    
    # Filter by notification type
    if notification_type:
        query = query.filter(MstNotification.notification_type == notification_type)
    
    # Order by priority and created_at
    query = query.order_by(
        MstNotification.priority.desc(),
        MstNotification.created_at.desc()
    ).limit(limit)
    
    return query.all()


def mark_notifications_as_read(
    db: Session,
    notification_ids: List[int],
    user_id: int
) -> int:
    """
    Mark notifications as read for a user.
    
    Args:
        db: Database session
        notification_ids: List of notification IDs
        user_id: User ID
        
    Returns:
        Number of notifications marked as read
    """
    ist = timezone(timedelta(hours=5, minutes=30))
    current_time_ist = datetime.now(ist).replace(tzinfo=None)
    
    count = 0
    for notification_id in notification_ids:
        # Check if tracker exists
        tracker = db.query(TrnNotificationTracker).filter(
            and_(
                TrnNotificationTracker.notification_id == notification_id,
                TrnNotificationTracker.user_id == user_id
            )
        ).first()
        
        if tracker:
            # Update existing tracker
            if not tracker.is_read:
                tracker.is_read = True
                tracker.read_at = current_time_ist
                count += 1
        else:
            # Create new tracker for broadcast notification
            tracker = TrnNotificationTracker(
                notification_id=notification_id,
                user_id=user_id,
                is_read=True,
                read_at=current_time_ist
            )
            db.add(tracker)
            count += 1
    
    db.commit()
    return count


def _notification_visibility_clause(
    user_id: int,
    *,
    has_all_locations_access: bool,
    accessible_location_ids: Optional[List[int]],
    has_all_checkpoints_access: bool,
    accessible_checkpoint_ids: Optional[List[int]],
):
    """SQLAlchemy filter: targeted notifications or in-scope broadcast."""
    from sqlalchemy import cast, Integer, text

    targeted = MstNotification.user_id == user_id

    if has_all_locations_access and has_all_checkpoints_access:
        return or_(targeted, MstNotification.user_id.is_(None))

    if not has_all_locations_access and not accessible_location_ids:
        return targeted

    if (
        not has_all_checkpoints_access
        and accessible_checkpoint_ids is not None
        and len(accessible_checkpoint_ids) == 0
    ):
        return targeted

    broadcast_parts = [MstNotification.user_id.is_(None)]
    if not has_all_locations_access:
        broadcast_parts.append(MstNotification.location_id.in_(accessible_location_ids))
    if not has_all_checkpoints_access and accessible_checkpoint_ids:
        cp_col = cast(
            MstNotification.context_data.op("->>")(text("'checkpoint_id'")),
            Integer,
        )
        broadcast_parts.append(
            or_(cp_col.in_(accessible_checkpoint_ids), cp_col.is_(None))
        )
    return or_(targeted, and_(*broadcast_parts))


def get_unread_count(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
    accessible_location_ids: Optional[List[int]] = None,
    has_all_locations_access: bool = False,
    accessible_checkpoint_ids: Optional[List[int]] = None,
    has_all_checkpoints_access: bool = False,
) -> int:
    """Unread count using the same visibility rules as get_user_notifications_with_access."""
    filters = [
        MstNotification.disabled == False,
        MstNotification.is_deleted == False,
        or_(
            MstNotification.expires_at.is_(None),
            MstNotification.expires_at > datetime.utcnow(),
        ),
        _notification_visibility_clause(
            user_id,
            has_all_locations_access=has_all_locations_access,
            accessible_location_ids=accessible_location_ids,
            has_all_checkpoints_access=has_all_checkpoints_access,
            accessible_checkpoint_ids=accessible_checkpoint_ids,
        ),
        or_(
            MstNotification.user_id == user_id,
            TrnNotificationTracker.user_id == user_id,
        ),
        or_(
            TrnNotificationTracker.is_read == False,
            TrnNotificationTracker.is_read.is_(None),
        ),
    ]
    if company_id is not None:
        filters.append(MstNotification.company_id == company_id)

    count = (
        db.query(func.count(MstNotification.notification_id))
        .outerjoin(
            TrnNotificationTracker,
            and_(
                MstNotification.notification_id == TrnNotificationTracker.notification_id,
                TrnNotificationTracker.user_id == user_id,
            ),
        )
        .filter(and_(*filters))
        .scalar()
    )
    return count or 0


def get_user_notifications_with_access(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
    accessible_location_ids: Optional[List[int]] = None,
    has_all_locations_access: bool = False,
    accessible_checkpoint_ids: Optional[List[int]] = None,
    has_all_checkpoints_access: bool = False,
    is_read: Optional[bool] = None,
    notification_type: Optional[str] = None,
    alert_category: Optional[str] = None,
    limit: int = 50,
) -> List[tuple]:
    """Notifications visible to the user (targeted, or broadcast with tracker + access)."""

    filters = [
        MstNotification.disabled == False,
        MstNotification.is_deleted == False,
        or_(
            MstNotification.expires_at.is_(None),
            MstNotification.expires_at > datetime.utcnow(),
        ),
    ]

    if company_id is not None:
        filters.append(MstNotification.company_id == company_id)

    query = db.query(MstNotification, TrnNotificationTracker).outerjoin(
        TrnNotificationTracker,
        and_(
            MstNotification.notification_id == TrnNotificationTracker.notification_id,
            TrnNotificationTracker.user_id == user_id,
        ),
    ).filter(and_(*filters))

    query = query.filter(
        _notification_visibility_clause(
            user_id,
            has_all_locations_access=has_all_locations_access,
            accessible_location_ids=accessible_location_ids,
            has_all_checkpoints_access=has_all_checkpoints_access,
            accessible_checkpoint_ids=accessible_checkpoint_ids,
        )
    )

    query = query.filter(
        or_(
            MstNotification.user_id == user_id,
            TrnNotificationTracker.user_id == user_id,
        )
    )

    if is_read is not None:
        if is_read:
            query = query.filter(TrnNotificationTracker.is_read == True)
        else:
            query = query.filter(
                or_(
                    TrnNotificationTracker.is_read == False,
                    TrnNotificationTracker.is_read.is_(None),
                )
            )

    if notification_type:
        query = query.filter(MstNotification.notification_type == notification_type)

    if alert_category:
        from sqlalchemy import cast, String, text

        query = query.filter(
            cast(
                MstNotification.context_data.op("->>")(text("'alert_category'")),
                String,
            )
            == alert_category
        )

    query = query.order_by(
        MstNotification.priority.desc(),
        MstNotification.created_at.desc(),
    ).limit(limit)

    return query.all()
