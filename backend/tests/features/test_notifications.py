from datetime import timedelta

import pytest

from app.features import buyer, notifications, officer
from app.schemas.notifications import NotificationFilters
from app.schemas.officer import OfficerFilters
from tests.fixtures.buyer import NOW, BuyerFixture


def test_notification_inbox_and_recipient_isolation(buyer_data: BuyerFixture) -> None:
    first, second = buyer_data.prepare_changes("one", "two")
    buyer_data.save(first, second)
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(first)
    assert notifications.inbox(buyer_data.session, NotificationFilters()).total == 0
    buyer_data.session.info["subject"] = "officer"
    filters = NotificationFilters(article="pPl", notification_type="Update", page_size=1)
    page = notifications.inbox(buyer_data.session, filters)
    assert (page.total, len(page.records)) == (2, 1)
    item = page.records[0]
    assert item.navigation_task_id == item.task_id
    assert (item.sender_user_id, item.sender_name, item.article_id) == ("buyer", "Buyer", "X")
    assert not item.is_read
    filters.page = 2
    assert (
        notifications.inbox(buyer_data.session, filters).records[0].notification_id
        != item.notification_id
    )
    for query in (
        NotificationFilters(article="milk"),
        NotificationFilters(notification_type="Other"),
    ):
        assert notifications.inbox(buyer_data.session, query).total == 0
    buyer_data.session.rollback()
    buyer_data.session.info["subject"] = "buyer"
    assert not notifications.mark_read(buyer_data.session, item.notification_id)
    notifications.mark_read(buyer_data.session)
    buyer_data.session.info["subject"] = "officer"
    assert notifications.unread_count(buyer_data.session).unread_count == 2
    buyer_data.session.rollback()
    assert notifications.mark_read(buyer_data.session, item.notification_id)
    assert notifications.mark_read(buyer_data.session, item.notification_id)
    assert notifications.unread_count(buyer_data.session).unread_count == 1
    buyer_data.session.rollback()
    notifications.mark_read(buyer_data.session)
    assert notifications.unread_count(buyer_data.session).unread_count == 0


def test_officer_events_and_exact_navigation(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    change = buyer_data.execution("a", "Assigned")
    buyer_data.execution("ab", "Assigned")
    buyer_data.execution("outside", "Assigned", rsc="C")
    officer.execute(buyer_data.session, change, lambda: NOW)
    change.updated_at = NOW
    change.status = change.target = "In Progress"
    change.comment = "Checking cases"
    later = NOW + timedelta(minutes=1)
    officer.execute(buyer_data.session, change, lambda: later)
    for key, count in (("task-a", 1), ("task-outside", 0), ("task-", 0)):
        filters = OfficerFilters(task_id=key)
        assert officer.worklist(buyer_data.session, later, filters).total == count
    buyer_data.session.info["subject"] = "buyer"
    records = notifications.inbox(buyer_data.session, NotificationFilters()).records
    assert len(records) == 2
    assert "Comment" in records[0].message
    assert "in progress" in records[1].message
    assert all(
        (
            row.sender_user_id == "officer" and row.navigation_task_id == change.task_id
            for row in records
        )
    )
    assert buyer_data.page(task_id=change.task_id).total == 1
    assert buyer_data.page(task_id="task-outside").total == 0
