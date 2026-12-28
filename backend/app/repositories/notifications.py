from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.models import Article, ICTUser, Notification, TaskVersion
from app.schemas.notifications import NotificationFilters, NotificationItem, NotificationPage


def inbox(session: Session, user: str, filters: NotificationFilters) -> NotificationPage:
    notice = Notification
    article = func.coalesce(Article.article_description, notice.article_name)
    query = (
        select(
            notice.notification_id, notice.notification_type, notice.message,
            notice.created_at, notice.is_read, notice.sender_user_id,
            ICTUser.user_name.label("sender_name"), notice.task_id, notice.task_updated_at,
            TaskVersion.status.label("task_status"), TaskVersion.article_id,
            article.label("article_name"),
        )
        .select_from(notice)
        .outerjoin(notice.task_version)
        .outerjoin(Article, Article.article_id == TaskVersion.article_id)
        .outerjoin(ICTUser, ICTUser.user_id == notice.sender_user_id)
        .where(notice.recipient_user_id == user)
    )
    if filters.notification_type:
        query = query.where(notice.notification_type == filters.notification_type)
    if filters.article:
        query = query.where(or_(
            article.icontains(filters.article, autoescape=True),
            TaskVersion.article_id.icontains(filters.article, autoescape=True),
        ))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    page = query.order_by(notice.created_at.desc(), notice.notification_id.desc()).offset(
        (filters.page - 1) * filters.page_size
    ).limit(filters.page_size)
    records = []
    for row in session.execute(page).mappings():
        # The event status is historical. The worklist checks access and status at click time.
        target = row.task_id if row.task_status in ("Assigned", "In Progress") else None
        records.append(NotificationItem(**row, navigation_task_id=target))
    return NotificationPage(records=records, total=total, page=filters.page, page_size=filters.page_size)


def unread_count(session: Session, user: str) -> int:
    return session.execute(select(func.count()).select_from(Notification).where(
        Notification.recipient_user_id == user, Notification.is_read.is_(False),
    )).scalar_one()


def mark_read(session: Session, user: str, notification_id: str | None) -> bool:
    statement = update(Notification).where(Notification.recipient_user_id == user)
    if notification_id is None:
        session.execute(statement.where(Notification.is_read.is_(False)).values(is_read=True))
        return True
    statement = statement.where(Notification.notification_id == notification_id)
    return session.scalar(statement.values(is_read=True).returning(Notification.notification_id)) is not None
