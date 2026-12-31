from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features import buyer, officer
from app.features.access import AccessDenied
from app.models import (
    ICTUser,
    Notification,
    PurchaseOrder,
    ReallocationRequest,
    TaskVersion,
    UserCategory,
    UserRSC,
)
from app.repositories import buyer as repository
from app.rules.buyer import alert_type
from app.schemas.buyer import ReviewRequest, Scope, TaskChange, WorklistFilters
from app.schemas.officer import OfficerFilters
from tests.fixtures.buyer import DAY, NOW, TODAY, BuyerFixture


def test_permissions_expiry_and_detail(buyer_data: BuyerFixture) -> None:
    buyer_data.line("outside", rsc="C")
    buyer_data.line("milk", article="Y")
    buyer_data.version("outside")
    buyer_data.version("milk")
    assert buyer_data.page(categories=["D"]).total == 0
    assert buyer.details(buyer_data.session, NOW, "task-outside", []) is None
    buyer_data.session.add_all(
        [
            UserCategory(user_id="buyer", category_id="D", is_active=True),
            ReallocationRequest(
                request_id="grant",
                requester_user_id="buyer",
                category_id="D",
                action_status="Approved",
                from_date=TODAY,
                till_date=TODAY,
            ),
        ]
    )
    assert list(buyer.categories(buyer_data.session, NOW)) == ["F", "D"]
    assert buyer_data.page(categories=["D"]).total == 1
    assert buyer.details(buyer_data.session, NOW, "task-milk", ["F"]) is None
    assert buyer.details(buyer_data.session, NOW + DAY, "task-milk", []) is None
    assert buyer.categories(buyer_data.session, NOW + DAY) == {"F": "Fruit"}
    buyer_data.session.info["subject"] = "officer"
    with pytest.raises(AccessDenied):
        buyer_data.page()


def test_alert_boundaries_and_inventory_without_tasks(buyer_data: BuyerFixture) -> None:
    for day, expected in (
        (-1, None),
        (6, "Low"),
        (7, "Medium"),
        (8, "Medium"),
        (9, "High"),
        (10, "High"),
        (11, "Medium"),
    ):
        assert alert_type(buyer_data.line(str(day), elapsed=day), TODAY) == expected
    buyer_data.version("6")
    buyer_data.line("empty", qty=0)
    buyer_data.version("empty")
    assert buyer_data.page().total == 1
    assert buyer_data.page().at_risk == 0
    result = buyer.insights(buyer_data.session, NOW, Scope())
    assert result.inventory == Decimal("61.50")
    assert result.at_risk == Decimal("51.25")
    assert sum((row.risk for row in result.distribution)) == result.at_risk
    assert sum((row.value for row in result.severity)) == result.inventory


def test_latest_at_instant_and_history(buyer_data: BuyerFixture) -> None:
    buyer_data.line("a")
    for hour, status in enumerate(
        ["Pending", "Assigned", "In Progress", "In Progress", "Completed"], 9
    ):
        buyer_data.version("a", status, hour)
    assert buyer_data.page().records[0].status == "In Progress"
    assert buyer.insights(buyer_data.session, NOW, Scope()).inventory == Decimal("10.25")
    task = buyer.details(buyer_data.session, NOW, "task-a", [])
    assert [row.updated_at.hour for row in task.action_history] == [12, 11, 10]
    assert task.action_history[-1].role_name == "Buyer"
    assert task.recommended == "Vendor Return"
    assert task.available["Markdown"].latest == TODAY + DAY
    assert (
        buyer.worklist(buyer_data.session, NOW + timedelta(hours=1), WorklistFilters()).total == 0
    )
    assert buyer.details(buyer_data.session, NOW + DAY, "task-a", []) is None


def test_deadlines_and_drill_filters(buyer_data: BuyerFixture) -> None:
    for key, status, due in (
        ("a", "Assigned", -1),
        ("b", "In Progress", 0),
        ("c", "Pending", -1),
        ("d", "Completed", -1),
    ):
        buyer_data.line(key, elapsed=11)
        buyer_data.version(key, status, due=due)
    buyer_data.line("else", rsc="B", vendor="W")
    buyer_data.version("else", "Assigned", due=-1)
    report = buyer.insights(buyer_data.session, NOW, Scope(vendors=["V"]))
    group = report.distribution[0]
    assert (group.overdue.count, group.today.count) == (1, 1)
    assert group.overdue.cost == Decimal("10.25")
    for condition, key in (("overdue", "a"), ("today", "b")):
        page = buyer_data.page(vendors=["V"], rscs=["A"], deadline=condition, alerts=["Medium"])
        assert [row.task_id for row in page.records] == ["task-" + key]
    pie = buyer.insights(buyer_data.session, NOW, Scope(rscs=["B"]))
    assert sum((row.value for row in pie.severity)) == Decimal("10.25")
    assert pie.inventory == Decimal("51.25")


def test_combined_filters_and_sorted_pagination(buyer_data: BuyerFixture) -> None:
    for key, cost, elapsed, due in (
        ("a", "10", 9, 7),
        ("b", "10", 10, -2),
        ("c", "99", 8, 0),
        ("d", "11", 9, 6),
        ("e", "10", 9, 8),
    ):
        buyer_data.line(key, cost, elapsed)
        buyer_data.version(key, due=due)
    first = buyer_data.page(page_size=2)
    assert (first.at_risk, first.critical, first.pending, first.projected) == (140, 4, 5, 140)
    assert [item.po_id for item in first.records] == ["d", "b"]
    assert [item.po_id for item in buyer_data.page(page=2, page_size=2).records] == ["a", "e"]
    assert (
        buyer_data.page(
            alerts=["High"],
            statuses=["Pending"],
            actions=["Markdown"],
            min_cost=10,
            max_cost=10,
            search="Appels",
            rscs=["A"],
            vendors=["V"],
        ).total
        == 3
    )
    assert buyer_data.page(search="task-a").total == 1


def test_bulk_assignment_and_replay(buyer_data: BuyerFixture) -> None:
    first, second = buyer_data.prepare_changes("one", "two")
    review = buyer.review(
        buyer_data.session, NOW, ReviewRequest(task_ids=[first.task_id, second.task_id])
    )
    assert review.total == Decimal("20.50")
    assert review.items[0].officer_id == "officer"
    buyer_data.session.rollback()
    second.action, second.markdown_percentage = "Vendor Return", None
    first.comment, second.comment = "", "Check delivery"
    buyer_data.save(first, second)
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(first)
    with pytest.raises(ValueError):
        buyer_data.save(first, first)
    assert buyer_data.page().pending == 2
    assert buyer_data.page().pending_ids == []
    rows = list(buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
    assert [r.status for r in rows] == ["Pending", "Pending", "Assigned", "Assigned"]
    assert {row.task_id: row.comment for row in rows[2:]} == {first.task_id: "", second.task_id: "Check delivery"}
    assert all(((r.buyer_user_id, r.executed_user_id) == ("buyer", "buyer") for r in rows[2:]))
    assert (
        buyer.details(buyer_data.session, NOW, first.task_id, []).action_history[0].status
        == "Assigned"
    )


def test_temporary_dispatch_then_permanent_edit(buyer_data: BuyerFixture) -> None:
    first, second = buyer_data.prepare_changes("one", "two")
    grant = ReallocationRequest(
        request_id="cover",
        requester_user_id="cover",
        category_id="F",
        from_date=TODAY,
        till_date=TODAY + DAY,
        action_status="Approved",
    )
    buyer_data.session.add_all(
        [
            ICTUser(user_id="cover", role_id=100, category_id="D"),
            UserCategory(user_id="cover", category_id="F", is_active=True),
            UserRSC(user_id="cover", rsc_number="A"),
            grant,
        ]
    )
    buyer_data.session.commit()
    buyer_data.session.info["subject"] = "cover"
    buyer_data.save(first, second)
    for item in (first, second):
        row = buyer_data.session.get(TaskVersion, (item.task_id, NOW))
        assert (row.buyer_user_id, row.executed_user_id) == ("buyer", "cover")
    notices = list(buyer_data.session.scalars(select(Notification)))
    assert len(notices) == 2
    assert all(
        (
            n.sender_user_id == "cover"
            and n.recipient_user_id == "officer"
            and (n.task_version.buyer_user_id == "buyer")
            for n in notices
        )
    )
    grant.action_status = "Declined"
    buyer_data.session.commit()
    buyer_data.session.info["subject"] = "buyer"
    first.status, first.updated_at, first.comment = "Assigned", NOW, "Checked"
    buyer_data.save(first, now=NOW + DAY)
    edit = buyer_data.session.get(TaskVersion, (first.task_id, NOW + DAY))
    assert (edit.buyer_user_id, edit.executed_user_id) == ("buyer", "buyer")


def test_dispatch_requires_unique_permanent_owner(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one")
    buyer_data.session.add_all(
        [
            ICTUser(user_id="extra", role_id=100, category_id="F"),
            UserRSC(user_id="extra", rsc_number="A"),
        ]
    )
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict, match="ambiguous"):
        buyer_data.save(change)
    assert buyer_data.page().pending == 1


def test_combined_edit_and_unchanged_comment(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one", status="Assigned")
    change.comment = "Review inventory"
    change.due_date = TODAY + DAY
    buyer_data.save(change)
    change.updated_at = NOW
    buyer_data.save(change, now=NOW + timedelta(minutes=1))
    notice = buyer_data.session.scalars(select(Notification)).one()
    assert "Due date" in notice.message
    assert "Comment" in notice.message
    assert notice.task_version.updated_at == NOW
    assert notice.task_version.task_id == change.task_id


def test_bulk_rejection_preserves_pending(buyer_data: BuyerFixture) -> None:
    first, second = buyer_data.prepare_changes("one", "two")
    second.due_date = TODAY + 2 * DAY
    with pytest.raises(ValueError):
        buyer_data.save(first, second)
    second.due_date = TODAY
    second.officer_id = "another"
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(first, second)
    assert buyer_data.page().pending == 2
    assert buyer_data.session.scalar(select(Notification)) is None


def test_edit_and_expired_revision(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one", status="In Progress")
    change.comment = "Check stock"
    change.due_date = TODAY + DAY
    buyer_data.save(change)
    change.updated_at = NOW
    change.action, change.markdown_percentage = "Donate", None
    with pytest.raises(ValueError):
        buyer_data.save(change, now=NOW + DAY)
    change.due_date = TODAY + 3 * DAY
    buyer_data.save(change, now=NOW + 2 * DAY)
    rows = list(buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
    assert [r.status for r in rows] == ["In Progress", "In Progress", "Assigned"]
    assert (rows[-1].officer_user_id, rows[-1].action_details) == ("officer", None)
    notices = list(
        buyer_data.session.scalars(select(Notification).order_by(Notification.created_at))
    )
    assert len(notices) == 2
    assert "Action changed to Donate" in notices[-1].message
    assert "Due date" in notices[-1].message
    assert notices[-1].task_version == rows[-1]


def test_changed_version_and_scope(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one")
    buyer_data.version("one", "Pending", hour=11)
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(change)
    buyer_data.session.get(UserCategory, ("buyer", "F")).is_active = False
    buyer_data.session.commit()
    with pytest.raises(AccessDenied):
        buyer_data.save(change)


def test_return_flag_and_stop_sell(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one")
    buyer_data.session.get(PurchaseOrder, "one").vendor_return_allowed = False
    buyer_data.session.commit()
    change.action, change.markdown_percentage = "Vendor Return", None
    with pytest.raises(ValueError):
        buyer_data.save(change)
    change.action, change.markdown_percentage = "Markdown", 30
    change.due_date = TODAY + DAY
    buyer_data.save(change, now=NOW + DAY)


def test_dispatch_percentage_limits(buyer_data: BuyerFixture) -> None:
    first, second = buyer_data.prepare_changes("one", "two")
    for invalid in (0, 100):
        first.markdown_percentage = invalid
        with pytest.raises(ValueError):
            buyer_data.save(first)
    with pytest.raises(ValueError):
        TaskChange.model_validate({**first.model_dump(), "markdown_percentage": 12.5})
    first.markdown_percentage, second.markdown_percentage = 1, 99
    buyer_data.save(first, second)


def test_missing_or_conflicting_mapping(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one")
    buyer_data.session.get(UserRSC, ("officer", "A")).rsc_number = "B"
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(change)
    buyer_data.session.add_all(
        [
            ICTUser(user_id="other", role_id=101, user_name="Other"),
            UserRSC(user_id="other", rsc_number="A"),
            UserRSC(user_id="officer", rsc_number="A"),
            UserCategory(user_id="other", category_id="F", is_active=True),
        ]
    )
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(change)


def test_assigned_edit_locks_action_and_allows_revision_without_comment(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one", status="Assigned")
    change.markdown_percentage = 35
    with pytest.raises(ValueError):
        buyer_data.save(change)
    change.markdown_percentage = 25
    change.due_date = TODAY + DAY
    buyer_data.save(change)
    change.updated_at = NOW
    change.action, change.markdown_percentage = "Dump", None
    change.due_date = TODAY + 6 * DAY
    change.comment = ""
    buyer_data.save(change, now=NOW + 6 * DAY)
    revision = buyer_data.session.get(TaskVersion, (change.task_id, NOW + 6 * DAY))
    assert (revision.status, revision.action_type, revision.comment) == ("Assigned", "Dump", "")


def test_future_version_blocks_dispatch(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("one")
    buyer_data.version("one", "Completed", hour=13)
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict):
        buyer_data.save(change)


def test_competing_dispatch_after_request_before_lock(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("race")
    lock_lines = repository.lock_lines

    def competing_save(session: Session, user: str, today: date, ids: list[str]) -> None:
        # A second reviewer commits while the first request is waiting for its PO lock.
        with Session(session.get_bind()) as other, other.begin():
            other.add(
                TaskVersion(
                    task_id=change.task_id,
                    rsc_number_article_id__po_id="race",
                    updated_at=NOW - timedelta(seconds=1),
                    status="Assigned",
                    officer_user_id="officer",
                    executed_user_id="buyer",
                    action_type="Dump",
                    due_date=TODAY,
                    alert_type="High",
                    article_id="X",
                    po_id="race",
                    rsc_number="A",
                    qty=5,
                    inventory_cost=Decimal("10.25"),
                )
            )
        lock_lines(session, user, today, ids)

    with patch.object(repository, "lock_lines", side_effect=competing_save):
        with pytest.raises(buyer.TaskConflict):
            buyer_data.save(change)
    assert buyer_data.page().records[0].action == "Dump"


def test_exposure_window_and_combined_deadlines(buyer_data: BuyerFixture) -> None:
    for key, days, due in (("past", -1, -1), ("now", 0, 0), ("six", 6, 1), ("seven", 7, 1)):
        po = buyer_data.line(key, "10", elapsed=14)
        po.stop_sell_date = TODAY + days * DAY
        po.code_date = TODAY + 10 * DAY
        buyer_data.version(key, "Assigned", due=due)
    assert buyer_data.page().projected == 20
    assert buyer_data.page(alerts=["Medium"]).projected == 10
    assert buyer_data.page(deadline="overdue").projected == 20
    assert buyer_data.page(deadline="both").total == 2
    buyer_data.officer_scope()
    assert officer.worklist(buyer_data.session, NOW, OfficerFilters(deadline="both")).total == 2


def test_buyer_inventory_changes_between_edits(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("edited")
    for minute, qty in enumerate((4, 3, 2)):
        po = buyer_data.session.get(PurchaseOrder, "edited")
        po.qty, po.inventory_cost = qty, Decimal(qty * 7)
        buyer_data.session.commit()
        now = NOW + timedelta(minutes=minute)
        buyer_data.save(change, now=now)
        change.updated_at = now
        change.status = "Assigned"
        change.comment = "Updated"
    versions = buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at))
    assert [(v.qty, v.inventory_cost) for v in versions] == [
        (5, Decimal("10.25")),
        (4, 28),
        (3, 21),
        (2, 14),
    ]


def test_review_keeps_selection_order_and_individual_action_windows(
    buyer_data: BuyerFixture,
) -> None:
    buyer_data.prepare_changes("return", "discount")
    buyer_data.session.get(PurchaseOrder, "discount").vendor_return_allowed = False
    selection = ReviewRequest(task_ids=["task-discount", "task-return"])
    discount, eligible = buyer.review(buyer_data.session, NOW, selection).items
    assert [discount.item.task_id, eligible.item.task_id] == selection.task_ids
    assert discount.recommended == "Markdown"
    assert "Vendor Return" not in discount.available
    assert eligible.recommended == "Vendor Return"
    assert eligible.available["Vendor Return"].latest == TODAY + DAY
    assert discount.available["Donate"].latest == TODAY + 5 * DAY
    assert discount.available["Dump"].suggested == TODAY + DAY


def test_review_recalculates_live_value_after_removal_without_writing(
    buyer_data: BuyerFixture,
) -> None:
    buyer_data.prepare_changes("keep", "remove")
    buyer_data.session.get(PurchaseOrder, "keep").inventory_cost = Decimal("13.75")
    both = buyer.review(
        buyer_data.session, NOW, ReviewRequest(task_ids=["task-keep", "task-remove"])
    )
    one = buyer.review(buyer_data.session, NOW, ReviewRequest(task_ids=["task-keep"]))
    assert (both.total, one.total) == (Decimal("24.00"), Decimal("13.75"))
    assert list(buyer_data.session.scalars(select(TaskVersion.status))) == ["Pending", "Pending"]
    assert buyer_data.session.scalar(select(Notification)) is None


@pytest.mark.parametrize("second", ("task-closed", "task-ready", "task-outside", "unknown"))
def test_review_rejects_partial_duplicate_or_inaccessible_selection(
    buyer_data: BuyerFixture, second: str
) -> None:
    buyer_data.prepare_changes("ready", "closed")
    buyer_data.version("closed", "Completed", hour=11)
    buyer_data.line("outside", rsc="C")
    buyer_data.version("outside")
    with pytest.raises(buyer.TaskConflict):
        buyer.review(buyer_data.session, NOW, ReviewRequest(task_ids=["task-ready", second]))


def test_worklist_ties_and_pending_selection_across_pages(buyer_data: BuyerFixture) -> None:
    for key in ("c", "a", "b"):
        buyer_data.line(key)
        buyer_data.version(key)
    expected = ["task-a", "task-b", "task-c"]
    for page, task_id in enumerate(expected, start=1):
        result = buyer_data.page(page=page, page_size=1)
        assert [item.task_id for item in result.records] == [task_id]
        assert result.pending_ids == expected
        assert result.at_risk == Decimal("30.75")


def test_worklist_one_sided_cost_bounds_include_exact_match(buyer_data: BuyerFixture) -> None:
    for key, cost in (("low", "0.99"), ("equal", "1.00"), ("high", "1.01")):
        buyer_data.line(key, cost)
        buyer_data.version(key)
    assert buyer_data.page(min_cost=1).pending_ids == ["task-high", "task-equal"]
    assert buyer_data.page(max_cost=1).pending_ids == ["task-equal", "task-low"]


def test_dispatch_rechecks_vendor_flag_after_review(buyer_data: BuyerFixture) -> None:
    (change,) = buyer_data.prepare_changes("return")
    review = buyer.review(buyer_data.session, NOW, ReviewRequest(task_ids=[change.task_id]))
    assert review.items[0].recommended == "Vendor Return"
    buyer_data.session.get(PurchaseOrder, "return").vendor_return_allowed = False
    buyer_data.session.commit()
    change.action, change.markdown_percentage = "Vendor Return", None
    with pytest.raises(ValueError):
        buyer_data.save(change)
    assert buyer_data.page().pending_ids == [change.task_id]
    assert buyer_data.session.scalar(select(Notification)) is None

def test_pending_count_ignores_only_status(buyer_data: BuyerFixture) -> None:
    for key, status, cost in (("a", "Pending", "10"), ("b", "Assigned", "20"),
                              ("c", "In Progress", "30"), ("d", "Completed", "40")):
        buyer_data.line(key, cost)
        buyer_data.version(key, status)
    for status in ("Pending", "Assigned", "In Progress"):
        page = buyer_data.page(statuses=[status])
        assert page.pending == 3 and page.total == 1
        assert page.pending_ids == (["task-a"] if status == "Pending" else [])
    assert buyer_data.page(statuses=["Pending"], min_cost=20).pending == 2
    assert buyer_data.page(statuses=["Assigned"], deadline="today").pending == 2
    assert buyer_data.page(statuses=["Pending"], search="task-c").pending == 1
    assert buyer_data.page(statuses=["Assigned"], rscs=["unknown"]).pending == 0
