from uuid import uuid4

from sqlalchemy.orm import Session

from app.features.access import notification_user
from app.models import Notification, TaskVersion
from app.repositories import notifications as repository
from app.schemas.notifications import NotificationFilters, NotificationPage, UnreadCount


def task_update(
    previous: TaskVersion, version: TaskVersion, article: str, recipient: str,
) -> Notification | None:
    """Build one unread update for the exact new version, without committing it."""
    changes = []
    if previous.status != version.status:
        changes.append("Task moved to in progress" if version.status == "In Progress"
                       else f"Task {version.status.lower()}")
    if (previous.action_type, previous.action_details) != (version.action_type, version.action_details):
        action = version.action_type
        if version.action_details is not None:
            action = f"{action} {version.action_details}%"
        changes.append(f"Action changed to {action}")
    if previous.due_date != version.due_date:
        changes.append(f"Due date changed to {version.due_date}")
    if version.comment and version.comment.strip() != (previous.comment or "").strip():
        changes.append("Comment added" if not previous.comment else "Comment updated")
    if not changes:
        return None
    return Notification(
        notification_id=str(uuid4()), recipient_user_id=recipient,
        sender_user_id=version.executed_user_id, task_version=version,
        notification_type="Update", article_name=article[:Notification.article_name.type.length],
        message=". ".join(changes) + ".", is_read=False, created_at=version.updated_at,
    )


def inbox(session: Session, filters: NotificationFilters) -> NotificationPage:
    return repository.inbox(session, notification_user(session), filters)


def unread_count(session: Session) -> UnreadCount:
    return UnreadCount(unread_count=repository.unread_count(session, notification_user(session)))


def mark_read(session: Session, notification_id: str | None = None) -> bool:
    with session.begin():
        return repository.mark_read(session, notification_user(session), notification_id)
