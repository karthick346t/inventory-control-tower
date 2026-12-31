from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.features.access import AccessDenied
from app.features.ai_feedback import relevant_feedback, save_feedback
from app.models import AIFeedback, ICTUser, ReallocationRequest, UserCategory, UserRSC
from tests.fixtures.buyer import DAY, NOW, BuyerFixture

VERSION = NOW.replace(hour=10)


@pytest.fixture
def feedback_session(buyer_data: BuyerFixture) -> Session:
    session = buyer_data.session
    AIFeedback.__table__.create(session.connection())
    buyer_data.prepare_changes("one")
    buyer_data.version("one", "Assigned", hour=11)
    buyer_data.line("outside", rsc="C")
    buyer_data.version("outside")
    session.add_all([
        ICTUser(user_id="cover", role_id=100, category_id="D"),
        UserRSC(user_id="cover", rsc_number="A"),
        UserCategory(user_id="cover", category_id="F", is_active=True),
        ReallocationRequest(
            request_id="grant", requester_user_id="cover", category_id="F",
            from_date=NOW.date(), till_date=NOW.date(), action_status="Approved",
        ),
    ])
    session.commit()
    return session


def test_exact_version_and_relevant_history(feedback_session: Session) -> None:
    session = feedback_session
    for hour in (10, 11):
        key = save_feedback(
            session, NOW + timedelta(minutes=hour), task_id="task-one",
            task_updated_at=VERSION.replace(hour=hour), action="Markdown",
            explanation="Original", feedback=f"Note {hour}",
        )
        with session.begin():
            row = session.get(AIFeedback, key)
            assert (row.buyer_user_id, row.category_id, row.task_id) == ("buyer", "F", "task-one")
            assert row.task_updated_at.hour == hour
            assert row.created_at.minute == hour

    later = NOW + DAY
    assert relevant_feedback(session, later, category_id="F", action="Markdown") == [
        ("Original", "Note 11"), ("Original", "Note 10"),
    ]
    assert relevant_feedback(session, later, category_id="F", action="Markdown", limit=1) == [
        ("Original", "Note 11"),
    ]
    assert relevant_feedback(session, later, category_id="F", action="Donate") == []
    assert relevant_feedback(session, later, category_id="D", action="Markdown") == []
    assert not session.in_transaction()


def test_author_scope_and_temporary_expiry(feedback_session: Session) -> None:
    session = feedback_session
    session.info["subject"] = "cover"
    save_feedback(
        session, NOW, task_id="task-one", task_updated_at=VERSION,
        action="Markdown", explanation="Original", feedback="Private",
    )
    assert relevant_feedback(session, NOW, category_id="F", action="Markdown") == [
        ("Original", "Private"),
    ]
    assert relevant_feedback(session, NOW + DAY, category_id="F", action="Markdown") == []
    session.info["subject"] = "buyer"
    assert relevant_feedback(session, NOW, category_id="F", action="Markdown") == []
    session.info["subject"] = "cover"
    with session.begin():
        session.get(ReallocationRequest, "grant").action_status = "Declined"
    assert relevant_feedback(session, NOW, category_id="F", action="Markdown") == []
    session.info["subject"] = "officer"
    with pytest.raises(AccessDenied):
        relevant_feedback(session, NOW, category_id="F", action="Markdown")


@pytest.mark.parametrize("task_id,version", [
    ("task-outside", VERSION), ("task-one", NOW), ("unknown", VERSION),
])
def test_inaccessible_version_rolls_back(
    feedback_session: Session, task_id: str, version: datetime,
) -> None:
    with pytest.raises(AccessDenied):
        save_feedback(
            feedback_session, NOW, task_id=task_id, task_updated_at=version,
            action="Markdown", explanation="Original", feedback="Note",
        )
    assert feedback_session.scalar(select(AIFeedback)) is None


def test_database_rejects_unknown_action(feedback_session: Session) -> None:
    with pytest.raises(IntegrityError):
        save_feedback(
            feedback_session, NOW, task_id="task-one", task_updated_at=VERSION,
            action="Unknown", explanation="Original", feedback="Note",
        )
    assert feedback_session.scalar(select(AIFeedback)) is None


def test_revoked_rsc_hides_prior_feedback(feedback_session: Session) -> None:
    session = feedback_session
    save_feedback(
        session, NOW, task_id="task-one", task_updated_at=VERSION,
        action="Markdown", explanation="Original", feedback="Note",
    )
    with session.begin():
        session.delete(session.get(UserRSC, ("buyer", "A")))
    assert relevant_feedback(session, NOW, category_id="F", action="Markdown") == []


def test_feedback_foreign_keys_and_version_order() -> None:
    keys = {
        tuple((element.parent.name, element.target_fullname) for element in constraint.elements)
        for constraint in AIFeedback.__table__.foreign_key_constraints
    }
    assert keys == {
        (("buyer_user_id", "sobeys.platform_user.user_id"),),
        (("category_id", "sobeys.dim_category.category_id"),),
        (("task_id", "sobeys.fact_task.task_id"), ("task_updated_at", "sobeys.fact_task.updated_at")),
    }
