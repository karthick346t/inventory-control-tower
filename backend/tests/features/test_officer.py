from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.features import buyer, notifications, officer
from app.features.access import AccessDenied
from app.features.completed_tasks import view_task
from app.models import ICTUser, Notification, PurchaseOrder, RoleScreen, TaskVersion
from app.schemas.notifications import NotificationFilters
from app.schemas.officer import OfficerBatch, OfficerChange, OfficerFilters
from tests.fixtures.buyer import DAY, NOW, TODAY, ZONE, BuyerFixture


def test_missing_owner_blocks_officer_update(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    change = buyer_data.execution("one", "Assigned")
    buyer_data.session.get(ICTUser, "buyer").category_id = "D"
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict, match="missing"):
        officer.execute(buyer_data.session, change, lambda: NOW)


def test_officer_latest_scope_and_history(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    buyer_data.line("wrong-rsc", rsc="B")
    buyer_data.line("wrong-category", article="Y")
    for key in ("reassigned", "done", "pending", "open"):
        buyer_data.line(key)
        buyer_data.version(key, "Pending", 8)
    for key in ("wrong-rsc", "wrong-category", "reassigned", "done", "open"):
        buyer_data.version(key, "Assigned", 9)
    buyer_data.version("done", "Completed", 10)
    buyer_data.version("open", "In Progress", 10)
    buyer_data.version("open", "Completed", 13)
    buyer_data.version("reassigned", "In Progress", 10)
    buyer_data.session.flush()
    buyer_data.session.query(TaskVersion).filter_by(
        task_id="task-reassigned", status="In Progress"
    ).update({"officer_user_id": "another"})
    page = officer.worklist(buyer_data.session, NOW, OfficerFilters())
    assert page.eligible == {"task-open": "In Progress"}
    assert officer.scope(buyer_data.session, NOW).categories == {"F": "Fruit"}
    for key in ("wrong-rsc", "wrong-category", "done", "pending", "reassigned"):
        assert officer.details(buyer_data.session, NOW, "task-" + key) is None
    detail = officer.details(buyer_data.session, NOW, "task-open")
    assert [event.status for event in detail.action_history] == ["In Progress", "Assigned"]
    assert officer.worklist(buyer_data.session, NOW + DAY, OfficerFilters()).total == 0
    buyer_data.session.info["subject"] = "buyer"
    buyer_data.session.add(RoleScreen(role_id=100, screen_no="4", role_name="Buyer"))
    with pytest.raises(AccessDenied):
        officer.worklist(buyer_data.session, NOW, OfficerFilters())
    with pytest.raises(AccessDenied):
        officer.details(buyer_data.session, NOW, "task-open")


def test_officer_filters_order_and_paging(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope("IC Officer")
    for key, cost, age in (
        ("a", "10", 9),
        ("b", "10", 10),
        ("c", "150", 7),
        ("d", "12", 9),
        ("e", "10", 9),
    ):
        buyer_data.line(key, cost, age, vendor="W" if key == "c" else "V")
        buyer_data.version(
            key, "In Progress" if key == "c" else "Assigned", due=-1 if key == "c" else 0
        )

    def page(**filters: object):
        return officer.worklist(buyer_data.session, NOW, OfficerFilters(**filters))

    assert [row.po_id for row in page(page_size=2).records] == ["d", "b"]
    assert [row.po_id for row in page(page=2, page_size=2).records] == ["a", "e"]
    assert len(page(page_size=1).eligible) == 5
    assert page(deadline="today").total == 4
    assert (
        page(
            deadline="overdue",
            due_date=TODAY - DAY,
            search="Appels",
            categories=["F"],
            vendors=["W"],
            actions=["Markdown"],
            alerts=["Medium"],
            statuses=["In Progress"],
        ).total
        == 1
    )
    assert page(search="task-c").total == 1
    for field, value in (
        ("categories", ["D"]),
        ("vendors", ["missing"]),
        ("actions", ["Dump"]),
        ("due_date", TODAY + DAY),
        ("statuses", ["Assigned"]),
        ("alerts", ["High"]),
    ):
        assert page(deadline="overdue", **{field: value}).total == 0


def test_officer_completion_outcomes_and_replay(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    changes = [
        buyer_data.execution(str(i), action=action, elapsed=15 if action == "Dump" else 10)
        for i, action in enumerate(("Vendor Return", "Markdown", "Donate", "Dump"))
    ]
    changes[0].comment = ""
    officer.execute(buyer_data.session, OfficerBatch(changes=changes), lambda: NOW)
    with pytest.raises(buyer.TaskConflict):
        officer.execute(buyer_data.session, changes[0], lambda: NOW + DAY)
    buyer_data.session.info["subject"] = "buyer"
    inbox = notifications.inbox(buyer_data.session, NotificationFilters())
    assert inbox.total == 4
    assert all(
        (
            item.task_status == "Completed"
            and item.navigation_task_id is None
            and (item.sender_user_id == "officer")
            for item in inbox.records
        )
    )
    assert buyer_data.page(task_id=changes[0].task_id).total == 0
    buyer_data.session.info["subject"] = "officer"
    for i, recovered in enumerate((100, 75, 0, 0)):
        completed = buyer_data.session.get(TaskVersion, (changes[i].task_id, NOW))
        assert completed.comment == changes[i].comment
        assert (completed.buyer_user_id, completed.executed_user_id) == ("buyer", "officer")
        po = buyer_data.session.get(PurchaseOrder, str(i))
        assert (po.qty, po.inventory_cost, po.qty_received) == (0, 0, 12)
        detail = view_task(buyer_data.session, changes[i].task_id, TODAY, ZONE)
        assert detail.product.quantity == 5
        outcome = detail.financial_outcome
        assert (outcome.cost_at_risk, outcome.value_recovered, outcome.shrink) == (
            100,
            recovered,
            100 - recovered,
        )
        assert [e.status for e in detail.action_history] == ["Completed", "In Progress", "Assigned"]
        assert detail.action_history[0].user_name == "Officer"
    assert officer.worklist(buyer_data.session, NOW, OfficerFilters()).total == 0


def test_officer_start_stale_and_comment(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope("IC Officer")
    change = buyer_data.execution("a", "Assigned")
    with pytest.raises(ValueError):
        officer.execute(
            buyer_data.session, change.model_copy(update={"target": "Completed"}), lambda: NOW
        )
    officer.execute(buyer_data.session, change, lambda: NOW)
    with pytest.raises(buyer.TaskConflict):
        officer.execute(buyer_data.session, change, lambda: NOW + DAY)
    change.updated_at = NOW
    change.status = "In Progress"
    change.target = "Completed"
    with pytest.raises(ValueError):
        officer.execute(buyer_data.session, change, lambda: NOW + DAY)
    change.target = "In Progress"
    change.comment = ""
    officer.execute(buyer_data.session, change, lambda: NOW + timedelta(minutes=1))
    change.updated_at = NOW + timedelta(minutes=1)
    change.comment = "Expired"
    officer.execute(buyer_data.session, change, lambda: NOW + DAY)
    rows = list(buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
    assert all(((r.buyer_user_id, r.executed_user_id) == ("buyer", "officer") for r in rows[1:]))
    assert [r.status for r in rows] == ["Assigned", "In Progress", "In Progress", "In Progress"]
    assert rows[-2].comment == ""
    assert (rows[-1].executed_user_id, rows[-1].comment, rows[-1].action_type) == (
        "officer",
        "Expired",
        "Markdown",
    )


def test_officer_atomic_expiry_and_scope(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    valid = buyer_data.execution("valid")
    expired = buyer_data.execution("expired", elapsed=11)
    denied = buyer_data.execution("denied", rsc="B")
    for action, age in (("Donate", 15), ("Vendor Return", 11)):
        with pytest.raises(ValueError):
            officer.execute(
                buyer_data.session,
                buyer_data.execution(action, action=action, elapsed=age),
                lambda: NOW,
            )
    with pytest.raises(buyer.TaskConflict):
        officer.execute(buyer_data.session, denied, lambda: NOW)
    with pytest.raises(ValueError):
        officer.execute(buyer_data.session, OfficerBatch(changes=[valid, expired]), lambda: NOW)
    assert buyer_data.session.get(PurchaseOrder, "valid").qty == 5
    assert officer.details(buyer_data.session, NOW, valid.task_id).item.status == "In Progress"
    buyer_data.session.rollback()
    start = buyer_data.execution("start", "Assigned", elapsed=11)
    with pytest.raises(ValueError):
        officer.execute(buyer_data.session, start, lambda: NOW)
    for batch in (
        [valid, valid],
        [valid, start],
        [valid.model_copy(update={"target": "In Progress"})],
    ):
        with pytest.raises(ValueError):
            OfficerBatch(changes=batch)
    with pytest.raises(ValueError):
        OfficerChange.model_validate({**valid.model_dump(), "qty": 8})


def test_officer_later_version_and_role(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    change = buyer_data.execution("race")
    buyer_data.version("race", "In Progress", 11)
    buyer_data.session.commit()
    with pytest.raises(buyer.TaskConflict):
        officer.execute(buyer_data.session, change, lambda: NOW)
    buyer_data.session.info["subject"] = "buyer"
    with pytest.raises(AccessDenied):
        officer.execute(buyer_data.session, change, lambda: NOW)
    assert buyer_data.session.get(PurchaseOrder, "race").qty == 5


def test_officer_rollback_after_flush(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    changes = [buyer_data.execution("a"), buyer_data.execution("b")]

    def fail_after_flush(session: Session, context: object) -> None:
        raise RuntimeError("Simulated database failure")

    event.listen(buyer_data.session, "after_flush", fail_after_flush, once=True)
    with pytest.raises(RuntimeError):
        officer.execute(buyer_data.session, OfficerBatch(changes=changes), lambda: NOW)
    assert buyer_data.session.scalar(select(Notification)) is None
    for key in ("a", "b"):
        po = buyer_data.session.get(PurchaseOrder, key)
        assert (po.qty, po.inventory_cost) == (5, 100)
    assert len(list(buyer_data.session.scalars(select(TaskVersion)))) == 4


def test_live_balance_snapshots_and_zero_completion(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    change = buyer_data.execution("balance", "Assigned")
    po = buyer_data.session.get(PurchaseOrder, "balance")
    po.qty, po.inventory_cost = 2, Decimal("40")
    buyer_data.session.commit()
    officer.execute(buyer_data.session, change, lambda: NOW)
    po = buyer_data.session.get(PurchaseOrder, "balance")
    po.qty, po.inventory_cost = 0, Decimal("0")
    buyer_data.session.commit()
    change.status, change.target, change.updated_at, change.comment = (
        "In Progress",
        "Completed",
        NOW,
        "Empty",
    )
    officer.execute(buyer_data.session, change, lambda: NOW + timedelta(minutes=1))
    rows = buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at))
    assert [(r.qty, r.inventory_cost) for r in rows] == [(5, 100), (2, 40), (0, 0)]
    outcome = view_task(buyer_data.session, change.task_id, TODAY, ZONE).financial_outcome
    assert (outcome.value_recovered, outcome.shrink) == (0, 0)
