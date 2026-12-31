from datetime import datetime
from uuid import UUID

import jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.inventory_config import Action
from app.core.security import signing_key
from app.features.access import AccessDenied, buyer_id
from app.features.buyer import TaskConflict
from app.features.buyer_reasoning import current_facts
from app.models import AIFeedback
from app.repositories import ai_feedback, buyer
from app.schemas.buyer import BuyerFeedback, ReasoningRequest


def submit_feedback(session: Session, now: datetime, submission: BuyerFeedback) -> None:
    """Accept one signed explanation per review item without dispatching the task."""
    try:
        claims = jwt.decode(
            submission.receipt, signing_key(), algorithms=["HS256"],
            audience="ict-buyer-feedback", issuer=settings.jwt_issuer,
            options={"require": ["exp", "sub", "jti", "selection", "action", "category", "explanation"]},
        )
    except jwt.InvalidTokenError:
        raise TaskConflict("Invalid or expired explanation. Review the task again.") from None

    selection = ReasoningRequest.model_validate(claims["selection"])
    with session.begin():
        user = buyer_id(session)
        if claims["sub"] != user:
            raise AccessDenied
        buyer.lock_lines(session, user, now.date(), [selection.task_id])
        facts = current_facts(session, now, selection)
        if facts.action != claims["action"] or facts.category != claims["category"]:
            raise TaskConflict("Recommendation changed. Review the task again.")

        # Reuse the signed receipt ID as the primary key so retries cannot append a second row.
        key = UUID(claims["jti"])
        existing = session.get(AIFeedback, key)
        if existing:
            if existing.feedback_text != submission.feedback:
                raise TaskConflict("Feedback already submitted.")
            return
        record = ai_feedback.add_feedback(
            session, user, now, task_id=selection.task_id, task_updated_at=selection.updated_at,
            action=facts.action, explanation=claims["explanation"], feedback=submission.feedback,
        )
        if record is None:
            raise AccessDenied
        record.feedback_id = key


def save_feedback(
    session: Session, now: datetime, *, task_id: str, task_updated_at: datetime,
    action: Action, explanation: str, feedback: str,
) -> UUID:
    """Persist the original explanation and its reviewed action under the actual Buyer."""
    with session.begin():
        record = ai_feedback.add_feedback(
            session, buyer_id(session), now, task_id=task_id, task_updated_at=task_updated_at,
            action=action, explanation=explanation, feedback=feedback,
        )
        if record is None:
            raise AccessDenied
        session.flush()
        return record.feedback_id


def relevant_feedback(
    session: Session, now: datetime, *, category_id: str, action: Action, limit: int = 5,
) -> list[tuple[str, str]]:
    """Materialize scoped text and end the read transaction before any inference."""
    with session.begin():
        return ai_feedback.recent_feedback(
            session, buyer_id(session), now, category_id=category_id, action=action, limit=limit,
        )
