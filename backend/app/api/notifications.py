from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.buyer import Instant, WorkspaceSession
from app.features import notifications
from app.schemas.notifications import NotificationFilters, NotificationPage, UnreadCount

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
def inbox(session: WorkspaceSession, now: Instant, filters: Annotated[NotificationFilters, Query()]) -> NotificationPage:
    return notifications.inbox(session, filters)


@router.get("/unread-count")
def unread_count(session: WorkspaceSession, now: Instant) -> UnreadCount:
    return notifications.unread_count(session)


@router.patch("/read-all", status_code=204)
def read_all(session: WorkspaceSession) -> None:
    notifications.mark_read(session)


@router.patch("/{notification_id}/read", status_code=204)
def read_one(session: WorkspaceSession, notification_id: str) -> None:
    if not notifications.mark_read(session, notification_id):
        raise HTTPException(404, "Notification unavailable")
