from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select

from app.features import officer
from app.features.generation import generate_pending_tasks
from app.models import (
    ICTUser,
    PurchaseOrder,
    ReallocationRequest,
    TaskVersion,
    UserCategory,
    UserRSC,
)
from app.schemas.buyer import TaskChange
from app.schemas.officer import OfficerChange
from tests.fixtures.buyer import DAY, NOW, TODAY, BuyerFixture


def test_generated_ids_survive_dispatch_and_completion(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    for key in ("PO0000123", "PO0000124"):
        buyer_data.line(key).qty_received = 12
    buyer_data.session.commit()
    assert generate_pending_tasks(buyer_data.session, lambda: NOW).created == 2
    ids = list(buyer_data.session.scalars(select(TaskVersion.task_id)))
    assert len(set(ids)) == 2
    for task_id in ids:
        assert task_id.startswith("TSK-")
        assert UUID(task_id[4:]).version == 4
    buyer_data.session.rollback()
    task_id = ids[0]
    minute = timedelta(minutes=1)
    buyer_data.session.info["subject"] = "buyer"
    buyer_data.save(
        TaskChange(
            task_id=task_id,
            updated_at=NOW,
            status="Pending",
            officer_id="officer",
            due_date=TODAY,
            action="Vendor Return",
        ),
        now=NOW + minute,
    )
    buyer_data.session.info["subject"] = "officer"
    for index, (status, target) in enumerate(
        [("Assigned", "In Progress"), ("In Progress", "Completed")], start=1
    ):
        change = OfficerChange(
            task_id=task_id,
            updated_at=NOW + index * minute,
            status=status,
            target=target,
            comment="Checked",
        )
        officer.execute(buyer_data.session, change, lambda: NOW + (index + 1) * minute)
    statuses = buyer_data.session.scalars(
        select(TaskVersion.status)
        .where(TaskVersion.task_id == task_id)
        .order_by(TaskVersion.updated_at)
    )
    assert list(statuses) == ["Pending", "Assigned", "In Progress", "Completed"]


def test_generation_and_refresh(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    buyer_data.line("medium", elapsed=7).vendor_return_allowed = False
    buyer_data.line("high")
    buyer_data.line("low", elapsed=6)
    buyer_data.line("future", elapsed=-1)
    buyer_data.line("zero", qty=0)
    buyer_data.line("unmapped", rsc="B")
    for key, status in (("sent", "Assigned"), ("busy", "In Progress"), ("done", "Completed")):
        buyer_data.line(key)
        buyer_data.version(key, status)
    buyer_data.session.commit()
    result = generate_pending_tasks(buyer_data.session, lambda: NOW)
    assert (result.evaluated, result.created, result.errors) == (7, 2, 1)
    again = generate_pending_tasks(buyer_data.session, lambda: NOW + timedelta(minutes=1))
    assert again.created + again.refreshed == 0
    rows = list(
        buyer_data.session.scalars(select(TaskVersion).where(TaskVersion.po_id == "medium"))
    )
    assert len(rows) == 1
    row = rows[0]
    assert (row.action_type, row.action_details, row.executed_user_id) == ("Markdown", None, None)
    assert (row.buyer_user_id, row.officer_user_id) == ("buyer", "officer")
    original = row.task_id
    buyer_data.session.get(PurchaseOrder, "medium").qty = 3
    buyer_data.session.commit()
    buyer_data.session.expunge_all()
    changed = generate_pending_tasks(buyer_data.session, lambda: NOW + 2 * DAY)
    assert changed.refreshed >= 1
    rows = list(
        buyer_data.session.scalars(
            select(TaskVersion)
            .where(TaskVersion.task_id == original)
            .order_by(TaskVersion.updated_at)
        )
    )
    assert [(r.qty, r.action_type) for r in rows] == [(5, "Markdown"), (3, "Markdown")]
    assert (
        len(
            list(
                buyer_data.session.scalars(
                    select(TaskVersion).where(TaskVersion.po_id.in_(["sent", "busy", "done"]))
                )
            )
        )
        == 3
    )


def test_generation_ambiguous_mapping_and_manual_runner(buyer_data: BuyerFixture) -> None:
    from scripts import generate_pending_tasks as runner

    buyer_data.officer_scope()
    buyer_data.line("ambiguous")
    buyer_data.session.add_all(
        [
            ICTUser(user_id="other", role_id=101, user_name="Other"),
            UserCategory(user_id="other", category_id="F", is_active=True),
            UserRSC(user_id="other", rsc_number="A"),
        ]
    )
    buyer_data.session.commit()
    with (
        patch.object(runner, "ict_session_factory", return_value=buyer_data.session),
        patch.object(runner, "dispose_engines") as dispose,
        patch("builtins.print") as output,
        patch.object(runner, "datetime") as clock,
    ):
        clock.now.return_value = NOW
        assert runner.main() == 1
        assert "created=0 refreshed=0 skipped=0 errors=1" in output.call_args_list[0].args[0]
        assert output.call_args.args[0] == "ambiguous_officer=1"
        dispose.assert_called_once()
    assert buyer_data.session.scalar(select(TaskVersion)) is None


def test_generation_permanent_owner_and_alert_changes_only(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    buyer_data.session.add_all(
        [
            ICTUser(user_id="cover", role_id=100, category_id="D", user_name="Cover"),
            UserCategory(user_id="cover", category_id="F", is_active=True),
            UserRSC(user_id="cover", rsc_number="A"),
            ReallocationRequest(
                request_id="temporary",
                requester_user_id="cover",
                category_id="F",
                action_status="Approved",
                from_date=TODAY,
                till_date=TODAY + 5 * DAY,
            ),
        ]
    )
    buyer_data.line("line", elapsed=7)
    buyer_data.session.commit()
    assert generate_pending_tasks(buyer_data.session, lambda: NOW).created == 1
    po = buyer_data.session.get(PurchaseOrder, "line")
    po.qty, po.inventory_cost, po.vendor_return_allowed = 3, Decimal("8.25"), False
    buyer_data.session.commit()
    same = generate_pending_tasks(buyer_data.session, lambda: NOW + DAY)
    assert (same.skipped, same.errors, same.refreshed) == (1, 0, 0)
    assert generate_pending_tasks(buyer_data.session, lambda: NOW + 2 * DAY).refreshed == 1
    assert generate_pending_tasks(buyer_data.session, lambda: NOW + 4 * DAY).refreshed == 1
    assert generate_pending_tasks(buyer_data.session, lambda: NOW + 4 * DAY).skipped == 1
    rows = list(buyer_data.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
    assert len({row.task_id for row in rows}) == 1
    assert [(r.alert_type, r.action_type) for r in rows] == [
        ("Medium", "Vendor Return"),
        ("High", "Markdown"),
        ("Medium", "Donate"),
    ]
    assert all(
        (
            r.buyer_user_id == "buyer" and r.executed_user_id is None and (r.action_details is None)
            for r in rows
        )
    )
    assert (rows[1].qty, rows[1].inventory_cost, rows[1].due_date) == (
        3,
        Decimal("8.25"),
        TODAY + 3 * DAY,
    )
    assert (po.qty, po.inventory_cost) == (3, Decimal("8.25"))


def test_generation_missing_and_ambiguous_permanent_buyers(buyer_data: BuyerFixture) -> None:
    buyer_data.officer_scope()
    buyer_data.line("line")
    buyer_data.session.get(ICTUser, "buyer").category_id = "D"
    buyer_data.session.commit()
    assert generate_pending_tasks(buyer_data.session, lambda: NOW).reasons == {"missing_buyer": 1}
    buyer_data.session.get(ICTUser, "buyer").category_id = "F"
    buyer_data.session.add_all(
        [
            ICTUser(user_id="second", role_id=100, category_id="F", user_name="Second"),
            UserRSC(user_id="second", rsc_number="A"),
        ]
    )
    buyer_data.session.commit()
    assert generate_pending_tasks(buyer_data.session, lambda: NOW).reasons == {"ambiguous_buyer": 1}
    assert buyer_data.session.scalar(select(TaskVersion)) is None
