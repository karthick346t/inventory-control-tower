from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.inventory_config import Action
from app.models import AIFeedback, Article, PurchaseOrder, TaskVersion
from app.repositories.access import assigned_rscs, permitted_categories


def _authorized_versions(buyer: str, now: datetime) -> Select:
    if now.utcoffset() is None:
        raise ValueError("A timezone-aware business instant is required")
    return (
        select(TaskVersion.task_id, TaskVersion.updated_at, Article.category_id)
        .join(TaskVersion.purchase_order)
        .join(Article, Article.article_id == PurchaseOrder.article_id)
        .where(
            TaskVersion.updated_at <= now,
            TaskVersion.article_id == PurchaseOrder.article_id,
            TaskVersion.rsc_number == PurchaseOrder.rsc_number,
            TaskVersion.po_id == PurchaseOrder.po_id,
            PurchaseOrder.rsc_number.in_(assigned_rscs(buyer)),
            Article.category_id.in_(permitted_categories(buyer, now.date())),
        )
    )


def add_feedback(
    session: Session, buyer: str, now: datetime, *, task_id: str, task_updated_at: datetime,
    action: Action, explanation: str, feedback: str,
) -> AIFeedback | None:
    """Stage feedback for an accessible version in the caller's transaction."""
    if task_updated_at.utcoffset() is None:
        raise ValueError("A timezone-aware task version is required")
    if not explanation.strip() or not feedback.strip():
        raise ValueError("Explanation and feedback must contain text")
    version = session.execute(_authorized_versions(buyer, now).where(
        TaskVersion.task_id == task_id, TaskVersion.updated_at == task_updated_at,
    )).one_or_none()
    if version is None:
        return None

    record = AIFeedback(
        buyer_user_id=buyer, task_id=task_id, task_updated_at=task_updated_at,
        category_id=version.category_id, action_type=action,
        original_explanation=explanation, feedback_text=feedback, created_at=now,
    )
    session.add(record)
    return record


def recent_feedback(
    session: Session, buyer: str, now: datetime, *, category_id: str, action: Action, limit: int = 5,
) -> list[tuple[str, str]]:
    """Return only explanation and feedback text, newest first."""
    if limit < 1:
        raise ValueError("Feedback limit must be positive")
    versions = _authorized_versions(buyer, now).subquery()
    query = (
        select(AIFeedback.original_explanation, AIFeedback.feedback_text)
        .join(
            versions,
            (versions.c.task_id == AIFeedback.task_id)
            & (versions.c.updated_at == AIFeedback.task_updated_at)
            & (versions.c.category_id == AIFeedback.category_id),
        )
        .where(
            AIFeedback.buyer_user_id == buyer,
            AIFeedback.category_id == category_id,
            AIFeedback.action_type == action,
            AIFeedback.created_at <= now,
        )
        .order_by(AIFeedback.created_at.desc(), AIFeedback.feedback_id.desc())
        .limit(limit)
    )
    return [(original, comment) for original, comment in session.execute(query)]
