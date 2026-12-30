import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from secrets import token_urlsafe
from time import time
from unittest.mock import patch
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import issue
from app.db.session import get_ict_session
from app.main import app
from app.features import buyer, notifications, officer
from app.features.generation import generate_pending_tasks
from app.features.access import AccessDenied
from app.features.completed_tasks import list_tasks, view_task
from app.models import (
    Article, Category, ICTUser, Notification, PurchaseOrder, ReallocationRequest, RoleScreen,
    TaskVersion, UserCategory, UserRSC, Vendor,
)
from app.repositories import buyer as repository
from app.rules.buyer import alert_type
from app.schemas.buyer import ReviewRequest, Scope, TaskChange, TaskChanges, WorklistFilters
from app.schemas.completed_tasks import TaskFilters
from app.schemas.notifications import NotificationFilters
from app.schemas.officer import OfficerBatch, OfficerChange, OfficerFilters

ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 23, 12, tzinfo=ZONE)
TODAY = NOW.date()
DAY = timedelta(days=1)


class BuyerTests(unittest.TestCase):
    def setUp(self) -> None:
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "buyer"
        self.addCleanup(self.session.close)
        # SQLite discards timezone offsets when returning task timestamps.
        @event.listens_for(self.session, "loaded_as_persistent")
        def restore_zone(session: Session, instance: object) -> None:
            if isinstance(instance, TaskVersion):
                instance.updated_at = instance.updated_at.replace(tzinfo=ZONE)

        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        connection.connection.driver_connection.create_function("timezone", 2, lambda zone, value: value)
        for model in (Article, Category, ICTUser, Notification, PurchaseOrder, ReallocationRequest, RoleScreen,
                      TaskVersion, UserCategory, UserRSC, Vendor):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
        self.session.add_all([
            ICTUser(user_id="buyer", role_id=100, category_id="F", user_name="Buyer"),
            ICTUser(user_id="officer", role_id=101, user_name="Officer"),
            RoleScreen(role_id=100, screen_no="1", role_name="Buyer"),
            RoleScreen(role_id=100, screen_no="3", role_name="Buyer"),
            RoleScreen(role_id=101, screen_no="3", role_name="QC Officer"),
            UserRSC(user_id="buyer", rsc_number="A"), UserRSC(user_id="buyer", rsc_number="B"),
            UserCategory(user_id="buyer", category_id="F", is_active=True),
            Category(category_id="F", category_name="Fruit"), Category(category_id="D", category_name="Dairy"),
            Article(article_id="X", category_id="F", article_description="Apples"),
            Article(article_id="Y", category_id="D", article_description="Milk"),
            Vendor(vendor_id="V", vendor_name="Farm"), Vendor(vendor_id="W", vendor_name="Market"),
        ])

    def line(self, key: str, cost: str = "10.25", elapsed: int = 9, rsc: str = "A",
             vendor: str = "V", article: str = "X", qty: int = 5) -> PurchaseOrder:
        received = TODAY - elapsed * DAY
        line = PurchaseOrder(
            rsc_number_article_id__po_id=key, rsc_number=rsc, po_id=key, article_id=article,
            vendor_id=vendor, qty=qty, inventory_cost=Decimal(cost), location="Cold",
            po_date_received=received, po_scheduled_date=received, stop_sell_date=received + 10 * DAY,
            code_date=received + 15 * DAY, vendor_return_allowed=True,
        )
        self.session.add(line)
        return line

    def version(self, key: str, status: str = "Pending", hour: int = 10, due: int = 0) -> None:
        po = self.session.get(PurchaseOrder, key)
        self.session.add(TaskVersion(
            task_id="task-" + key, rsc_number_article_id__po_id=key, updated_at=NOW.replace(hour=hour),
            status=status, due_date=TODAY + due * DAY, action_type="Markdown", action_details=25,
            officer_user_id="officer", executed_user_id="buyer" if status == "Assigned" else "officer",
            article_id=po.article_id, rsc_number=po.rsc_number, alert_type="High", po_id=key,
            inventory_cost=po.inventory_cost, qty=po.qty,
        ))

    def page(self, **filters: object):
        return buyer.worklist(self.session, NOW, WorklistFilters(**filters))

    def test_permissions_expiry_and_detail(self) -> None:
        self.line("outside", rsc="C")
        self.line("milk", article="Y")
        self.version("outside")
        self.version("milk")
        self.assertEqual(self.page(categories=["D"]).total, 0)
        self.assertIsNone(buyer.details(self.session, NOW, "task-outside", []))
        self.session.add_all([
            UserCategory(user_id="buyer", category_id="D", is_active=True),
            ReallocationRequest(request_id="grant", requester_user_id="buyer", category_id="D",
                                action_status="Approved", from_date=TODAY, till_date=TODAY),
        ])
        self.assertEqual(list(buyer.categories(self.session, NOW)), ["F", "D"])
        self.assertEqual(self.page(categories=["D"]).total, 1)
        self.assertIsNone(buyer.details(self.session, NOW, "task-milk", ["F"]))
        self.assertIsNone(buyer.details(self.session, NOW + DAY, "task-milk", []))
        self.assertEqual(buyer.categories(self.session, NOW + DAY), {"F": "Fruit"})
        self.session.info["subject"] = "officer"
        with self.assertRaises(AccessDenied):
            self.page()

    def test_alert_boundaries_and_inventory_without_tasks(self) -> None:
        for day, expected in ((-1, None), (6, "Low"), (7, "Medium"), (8, "Medium"),
                              (9, "High"), (10, "High"), (11, "Medium")):
            self.assertEqual(alert_type(self.line(str(day), elapsed=day), TODAY), expected)
        self.version("6")
        self.line("empty", qty=0)
        self.version("empty")
        self.assertEqual(self.page().total, 1)
        self.assertEqual(self.page().at_risk, 0)
        result = buyer.insights(self.session, NOW, Scope())
        self.assertEqual(result.inventory, Decimal("61.50"))
        self.assertEqual(result.at_risk, Decimal("51.25"))
        self.assertEqual(sum(row.risk for row in result.distribution), result.at_risk)
        self.assertEqual(sum(row.value for row in result.severity), result.inventory)

    def test_latest_at_instant_and_history(self) -> None:
        self.line("a")
        for hour, status in enumerate(["Pending", "Assigned", "In Progress", "In Progress", "Completed"], 9):
            self.version("a", status, hour)
        self.assertEqual(self.page().records[0].status, "In Progress")
        self.assertEqual(buyer.insights(self.session, NOW, Scope()).inventory, Decimal("10.25"))
        task = buyer.details(self.session, NOW, "task-a", [])
        self.assertEqual([row.updated_at.hour for row in task.action_history], [12, 11, 10])
        self.assertEqual(task.action_history[-1].role_name, "Buyer")
        self.assertEqual(task.recommended, "Vendor Return")
        self.assertEqual(task.available["Markdown"].latest, TODAY + DAY)
        self.assertEqual(buyer.worklist(self.session, NOW + timedelta(hours=1), WorklistFilters()).total, 0)
        self.assertIsNone(buyer.details(self.session, NOW + DAY, "task-a", []))

    def test_deadlines_and_drill_filters(self) -> None:
        for key, status, due in (("a", "Assigned", -1), ("b", "In Progress", 0),
                                 ("c", "Pending", -1), ("d", "Completed", -1)):
            self.line(key, elapsed=11)
            self.version(key, status, due=due)
        self.line("else", rsc="B", vendor="W")
        self.version("else", "Assigned", due=-1)
        report = buyer.insights(self.session, NOW, Scope(vendors=["V"]))
        group = report.distribution[0]
        self.assertEqual((group.overdue.count, group.today.count), (1, 1))
        self.assertEqual(group.overdue.cost, Decimal("10.25"))
        for condition, key in (("overdue", "a"), ("today", "b")):
            page = self.page(vendors=["V"], rscs=["A"], deadline=condition, alerts=["Medium"])
            self.assertEqual([row.task_id for row in page.records], ["task-" + key])
        pie = buyer.insights(self.session, NOW, Scope(rscs=["B"]))
        self.assertEqual(sum(row.value for row in pie.severity), Decimal("10.25"))
        self.assertEqual(pie.inventory, Decimal("51.25"))

    def test_combined_filters_and_sorted_pagination(self) -> None:
        for key, cost, elapsed, due in (("a", "10", 9, 7), ("b", "10", 10, -2),
                                       ("c", "99", 8, 0), ("d", "11", 9, 6), ("e", "10", 9, 8)):
            self.line(key, cost, elapsed)
            self.version(key, due=due)
        first = self.page(page_size=2)
        self.assertEqual((first.at_risk, first.critical, first.pending, first.projected), (140, 4, 5, 140))
        self.assertEqual([item.po_id for item in first.records], ["d", "b"])
        self.assertEqual([item.po_id for item in self.page(page=2, page_size=2).records], ["a", "e"])
        self.assertEqual(self.page(alerts=["High"], statuses=["Pending"], actions=["Markdown"],
                                   min_cost=10, max_cost=10, search="Appels", rscs=["A"], vendors=["V"]).total, 3)
        self.assertEqual(self.page(search="task-a").total, 1)

    def test_typo_in_hyphenated_article(self) -> None:
        self.session.get(Article, "X").article_description = "Turkey-free Beef Meatballs"
        self.line("a")
        self.version("a")
        self.assertEqual(self.page(search="turkey").total, 1)
        self.assertEqual(self.page(search="tarkey", rscs=["A"]).total, 1)
        self.assertEqual(self.page(search="tarkey", rscs=["B"]).total, 0)
        self.assertEqual(self.page(search="tarkzz").total, 0)

    def test_completed_filters_and_future_completion(self) -> None:
        self.line("a")
        self.version("a", "Pending")
        self.version("a", "Completed", 13)
        self.assertEqual(list_tasks(self.session, TaskFilters(), TODAY, ZONE, NOW).total, 0)
        later = NOW + timedelta(hours=2)
        self.assertEqual(list_tasks(self.session, TaskFilters(categories=["D"]), TODAY, ZONE, later).total, 0)
        self.assertEqual(list_tasks(self.session, TaskFilters(categories=["F"]), TODAY, ZONE, later).total, 1)

    def prepare_changes(self, *keys: str, status: str = "Pending") -> list[TaskChange]:
        self.session.add_all([
            UserRSC(user_id="officer", rsc_number="A"),
            UserCategory(user_id="officer", category_id="F", is_active=True),
        ])
        for key in keys:
            self.line(key)
            self.version(key, status)
        self.session.commit()
        return [TaskChange(
            task_id="task-" + key, updated_at=NOW.replace(hour=10), status=status,
            officer_id="officer", due_date=TODAY, action="Markdown", markdown_percentage=25,
        ) for key in keys]

    def save(self, *changes: TaskChange, now: datetime = NOW) -> None:
        buyer.save_changes(self.session, TaskChanges(changes=list(changes)), lambda: now)

    def test_direct_dispatch_rejects_invalid_dates_and_markdown(self) -> None:
        item, = self.prepare_changes("dispatch")
        self.enterContext(patch.dict(app.dependency_overrides, {get_ict_session: lambda: self.session}))
        self.enterContext(patch.object(settings, "jwt_secret", SecretStr(token_urlsafe(48))))
        clock = self.enterContext(patch("app.api.buyer.datetime"))
        clock.now.return_value = NOW
        client = TestClient(app)
        self.addCleanup(client.close)
        issued = int(time())
        client.cookies.set("access_token", issue("buyer", "access", "test", issued, issued + 60))
        client.headers["X-CSRF-Token"] = "test"
        url = settings.api_prefix + "/buyer/task-changes"
        form = item.model_dump(mode="json")
        for invalid in [{"due_date": (TODAY - DAY).isoformat()}, {"due_date": (TODAY + 2 * DAY).isoformat()},
                        {"markdown_percentage": None}, {"markdown_percentage": 0},
                        {"markdown_percentage": 100}, {"markdown_percentage": 12.5}]:
            with self.subTest(invalid=invalid):
                self.assertEqual(client.post(url, json={"changes": [form | invalid]}).status_code, 422)
        self.assertEqual(client.post(url, json={"changes": [form]}).status_code, 204)

        # An existing overdue date can remain on a comment, but cannot be moved further back.
        clock.now.return_value = NOW + DAY
        edit = form | {"status": "Assigned", "updated_at": NOW.isoformat(), "comment": "Checked"}
        for invalid in [{"due_date": (TODAY - DAY).isoformat()}, {"markdown_percentage": 30}]:
            self.assertEqual(client.post(url, json={"changes": [edit | invalid]}).status_code, 422)
        self.assertEqual(client.post(url, json={"changes": [edit]}).status_code, 204)

    def test_bulk_assignment_and_replay(self) -> None:
        first, second = self.prepare_changes("one", "two")
        review = buyer.review(self.session, NOW, ReviewRequest(task_ids=[first.task_id, second.task_id]))
        self.assertEqual(review.total, Decimal("20.50"))
        self.assertEqual(review.items[0].officer_id, "officer")
        self.session.rollback()
        second.action, second.markdown_percentage = "Vendor Return", None
        self.save(first, second)
        with self.assertRaises(buyer.TaskConflict):
            self.save(first)
        with self.assertRaises(ValueError):
            self.save(first, first)
        self.assertEqual(self.page().pending, 0)
        rows = list(self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
        self.assertEqual([r.status for r in rows], ["Pending", "Pending", "Assigned", "Assigned"])
        self.assertTrue(all((r.buyer_user_id, r.executed_user_id) == ("buyer", "buyer") for r in rows[2:]))
        self.assertEqual(buyer.details(self.session, NOW, first.task_id, []).action_history[0].status, "Assigned")

    def test_temporary_dispatch_then_permanent_edit(self) -> None:
        first, second = self.prepare_changes("one", "two")
        grant = ReallocationRequest(request_id="cover", requester_user_id="cover", category_id="F",
                                    from_date=TODAY, till_date=TODAY + DAY, action_status="Approved")
        self.session.add_all([
            ICTUser(user_id="cover", role_id=100, category_id="D"),
            UserCategory(user_id="cover", category_id="F", is_active=True),
            UserRSC(user_id="cover", rsc_number="A"), grant,
        ])
        self.session.commit()
        self.session.info["subject"] = "cover"
        self.save(first, second)
        for item in (first, second):
            row = self.session.get(TaskVersion, (item.task_id, NOW))
            self.assertEqual((row.buyer_user_id, row.executed_user_id), ("buyer", "cover"))
        notices = list(self.session.scalars(select(Notification)))
        self.assertEqual(len(notices), 2)
        self.assertTrue(all(n.sender_user_id == "cover" and n.recipient_user_id == "officer"
                            and n.task_version.buyer_user_id == "buyer" for n in notices))
        grant.action_status = "Declined"
        self.session.commit()
        self.session.info["subject"] = "buyer"
        first.status, first.updated_at, first.comment = "Assigned", NOW, "Checked"
        self.save(first, now=NOW + DAY)
        edit = self.session.get(TaskVersion, (first.task_id, NOW + DAY))
        self.assertEqual((edit.buyer_user_id, edit.executed_user_id), ("buyer", "buyer"))

    def test_missing_owner_blocks_officer_update(self) -> None:
        self.officer_scope()
        change = self.execution("one", "Assigned")
        self.session.get(ICTUser, "buyer").category_id = "D"
        self.session.commit()
        with self.assertRaisesRegex(buyer.TaskConflict, "missing"):
            officer.execute(self.session, change, lambda: NOW)

    def test_dispatch_requires_unique_permanent_owner(self) -> None:
        change, = self.prepare_changes("one")
        self.session.add_all([ICTUser(user_id="extra", role_id=100, category_id="F"),
                              UserRSC(user_id="extra", rsc_number="A")])
        self.session.commit()
        with self.assertRaisesRegex(buyer.TaskConflict, "ambiguous"):
            self.save(change)
        self.assertEqual(self.page().pending, 1)

    def test_notification_inbox_and_recipient_isolation(self) -> None:
        first, second = self.prepare_changes("one", "two")
        self.save(first, second)
        with self.assertRaises(buyer.TaskConflict):
            self.save(first)
        self.assertEqual(notifications.inbox(self.session, NotificationFilters()).total, 0)
        self.session.info["subject"] = "officer"
        filters = NotificationFilters(article="pPl", notification_type="Update", page_size=1)
        page = notifications.inbox(self.session, filters)
        self.assertEqual((page.total, len(page.records)), (2, 1))
        item = page.records[0]
        self.assertEqual(item.navigation_task_id, item.task_id)
        self.assertEqual((item.sender_user_id, item.sender_name, item.article_id), ("buyer", "Buyer", "X"))
        self.assertFalse(item.is_read)
        filters.page = 2
        self.assertNotEqual(notifications.inbox(self.session, filters).records[0].notification_id,
                            item.notification_id)
        for query in (NotificationFilters(article="milk"), NotificationFilters(notification_type="Other")):
            self.assertEqual(notifications.inbox(self.session, query).total, 0)
        self.session.rollback()
        self.session.info["subject"] = "buyer"
        self.assertFalse(notifications.mark_read(self.session, item.notification_id))
        notifications.mark_read(self.session)
        self.session.info["subject"] = "officer"
        self.assertEqual(notifications.unread_count(self.session).unread_count, 2)
        self.session.rollback()
        self.assertTrue(notifications.mark_read(self.session, item.notification_id))
        self.assertTrue(notifications.mark_read(self.session, item.notification_id))
        self.assertEqual(notifications.unread_count(self.session).unread_count, 1)
        self.session.rollback()
        notifications.mark_read(self.session)
        self.assertEqual(notifications.unread_count(self.session).unread_count, 0)

    def test_combined_edit_and_unchanged_comment(self) -> None:
        change, = self.prepare_changes("one", status="Assigned")
        change.comment = "Review inventory"
        change.due_date = TODAY + DAY
        self.save(change)
        change.updated_at = NOW
        self.save(change, now=NOW + timedelta(minutes=1))
        notice = self.session.scalars(select(Notification)).one()
        self.assertIn("Due date", notice.message)
        self.assertIn("Comment", notice.message)
        self.assertEqual(notice.task_version.updated_at, NOW)
        self.assertEqual(notice.task_version.task_id, change.task_id)

    def test_officer_events_and_exact_navigation(self) -> None:
        self.officer_scope()
        change = self.execution("a", "Assigned")
        self.execution("ab", "Assigned")
        self.execution("outside", "Assigned", rsc="C")
        officer.execute(self.session, change, lambda: NOW)
        change.updated_at = NOW
        change.status = change.target = "In Progress"
        change.comment = "Checking cases"
        later = NOW + timedelta(minutes=1)
        officer.execute(self.session, change, lambda: later)
        for key, count in (("task-a", 1), ("task-outside", 0), ("task-", 0)):
            filters = OfficerFilters(task_id=key)
            self.assertEqual(officer.worklist(self.session, later, filters).total, count)
        self.session.info["subject"] = "buyer"
        records = notifications.inbox(self.session, NotificationFilters()).records
        self.assertEqual(len(records), 2)
        self.assertIn("Comment", records[0].message)
        self.assertIn("in progress", records[1].message)
        self.assertTrue(all(row.sender_user_id == "officer" and row.navigation_task_id == change.task_id
                            for row in records))
        self.assertEqual(self.page(task_id=change.task_id).total, 1)
        self.assertEqual(self.page(task_id="task-outside").total, 0)

    def test_bulk_rejection_preserves_pending(self) -> None:
        first, second = self.prepare_changes("one", "two")
        second.due_date = TODAY + 2 * DAY
        with self.assertRaises(ValueError):
            self.save(first, second)
        second.due_date = TODAY
        second.officer_id = "another"
        with self.assertRaises(buyer.TaskConflict):
            self.save(first, second)
        self.assertEqual(self.page().pending, 2)
        self.assertIsNone(self.session.scalar(select(Notification)))

    def test_edit_and_expired_revision(self) -> None:
        change, = self.prepare_changes("one", status="In Progress")
        change.comment = "Check stock"
        change.due_date = TODAY + DAY
        self.save(change)
        change.updated_at = NOW
        change.action, change.markdown_percentage = "Donate", None
        with self.assertRaises(ValueError):
            self.save(change, now=NOW + DAY)
        change.due_date = TODAY + 3 * DAY
        self.save(change, now=NOW + 2 * DAY)
        rows = list(self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
        self.assertEqual([r.status for r in rows], ["In Progress", "In Progress", "Assigned"])
        self.assertEqual((rows[-1].officer_user_id, rows[-1].action_details), ("officer", None))
        notices = list(self.session.scalars(select(Notification).order_by(Notification.created_at)))
        self.assertEqual(len(notices), 2)
        self.assertIn("Action changed to Donate", notices[-1].message)
        self.assertIn("Due date", notices[-1].message)
        self.assertEqual(notices[-1].task_version, rows[-1])

    def test_changed_version_and_scope(self) -> None:
        change, = self.prepare_changes("one")
        self.version("one", "Pending", hour=11)
        self.session.commit()
        with self.assertRaises(buyer.TaskConflict):
            self.save(change)
        self.session.get(UserCategory, ("buyer", "F")).is_active = False
        self.session.commit()
        with self.assertRaises(AccessDenied):
            self.save(change)

    def test_return_flag_and_stop_sell(self) -> None:
        change, = self.prepare_changes("one")
        self.session.get(PurchaseOrder, "one").vendor_return_allowed = False
        self.session.commit()
        change.action, change.markdown_percentage = "Vendor Return", None
        with self.assertRaises(ValueError):
            self.save(change)
        change.action, change.markdown_percentage = "Markdown", 30
        change.due_date = TODAY + DAY
        self.save(change, now=NOW + DAY)

    def test_dispatch_percentage_limits(self) -> None:
        first, second = self.prepare_changes("one", "two")
        for invalid in (0, 100):
            first.markdown_percentage = invalid
            with self.assertRaises(ValueError):
                self.save(first)
        with self.assertRaises(ValueError):
            TaskChange.model_validate({**first.model_dump(), "markdown_percentage": 12.5})
        first.markdown_percentage, second.markdown_percentage = 1, 99
        self.save(first, second)

    def test_missing_or_conflicting_mapping(self) -> None:
        change, = self.prepare_changes("one")
        self.session.get(UserRSC, ("officer", "A")).rsc_number = "B"
        self.session.commit()
        with self.assertRaises(buyer.TaskConflict):
            self.save(change)
        self.session.add_all([
            ICTUser(user_id="other", role_id=101, user_name="Other"),
            UserRSC(user_id="other", rsc_number="A"), UserRSC(user_id="officer", rsc_number="A"),
            UserCategory(user_id="other", category_id="F", is_active=True),
        ])
        self.session.commit()
        with self.assertRaises(buyer.TaskConflict):
            self.save(change)

    def test_assigned_edit_locks_action_and_requires_revision_comment(self) -> None:
        change, = self.prepare_changes("one", status="Assigned")
        change.markdown_percentage = 35
        with self.assertRaises(ValueError):
            self.save(change)
        change.markdown_percentage = 25
        change.due_date = TODAY + DAY
        self.save(change)
        change.updated_at = NOW
        change.action, change.markdown_percentage = "Dump", None
        change.due_date = TODAY + 6 * DAY
        with self.assertRaises(ValueError):
            self.save(change, now=NOW + 6 * DAY)
        change.comment = "Code date reached"
        self.save(change, now=NOW + 6 * DAY)

    def test_future_version_blocks_dispatch(self) -> None:
        change, = self.prepare_changes("one")
        self.version("one", "Completed", hour=13)
        self.session.commit()
        with self.assertRaises(buyer.TaskConflict):
            self.save(change)

    def test_competing_dispatch_after_request_before_lock(self) -> None:
        change, = self.prepare_changes("race")
        lock_lines = repository.lock_lines

        def competing_save(session: Session, user: str, today: date, ids: list[str]) -> None:
            # A second reviewer commits while the first request is waiting for its PO lock.
            with Session(session.get_bind()) as other, other.begin():
                other.add(TaskVersion(
                    task_id=change.task_id, rsc_number_article_id__po_id="race",
                    updated_at=NOW - timedelta(seconds=1), status="Assigned",
                    officer_user_id="officer", executed_user_id="buyer", action_type="Dump",
                    due_date=TODAY, alert_type="High", article_id="X", po_id="race", rsc_number="A",
                    qty=5, inventory_cost=Decimal("10.25"),
                ))
            lock_lines(session, user, today, ids)

        with patch.object(repository, "lock_lines", side_effect=competing_save):
            with self.assertRaises(buyer.TaskConflict):
                self.save(change)
        self.assertEqual(self.page().records[0].action, "Dump")

    def officer_scope(self, role: str = "QC Officer") -> None:
        self.session.info["subject"] = "officer"
        self.session.get(RoleScreen, (101, "3")).role_name = role
        self.session.add_all([
            RoleScreen(role_id=101, screen_no="4", role_name=role),
            UserRSC(user_id="officer", rsc_number="A"),
            UserCategory(user_id="officer", category_id="F", is_active=True),
        ])

    def test_officer_latest_scope_and_history(self) -> None:
        self.officer_scope()
        self.line("wrong-rsc", rsc="B")
        self.line("wrong-category", article="Y")
        for key in ("reassigned", "done", "pending", "open"):
            self.line(key)
            self.version(key, "Pending", 8)
        for key in ("wrong-rsc", "wrong-category", "reassigned", "done", "open"):
            self.version(key, "Assigned", 9)
        self.version("done", "Completed", 10)
        self.version("open", "In Progress", 10)
        self.version("open", "Completed", 13)
        self.version("reassigned", "In Progress", 10)
        self.session.flush()
        self.session.query(TaskVersion).filter_by(task_id="task-reassigned", status="In Progress").update(
            {"officer_user_id": "another"})
        page = officer.worklist(self.session, NOW, OfficerFilters())
        self.assertEqual(page.eligible, {"task-open": "In Progress"})
        self.assertEqual(officer.scope(self.session, NOW).categories, {"F": "Fruit"})
        for key in ("wrong-rsc", "wrong-category", "done", "pending", "reassigned"):
            self.assertIsNone(officer.details(self.session, NOW, "task-" + key))
        detail = officer.details(self.session, NOW, "task-open")
        self.assertEqual([event.status for event in detail.action_history], ["In Progress", "Assigned"])
        self.assertEqual(officer.worklist(self.session, NOW + DAY, OfficerFilters()).total, 0)
        self.session.info["subject"] = "buyer"
        self.session.add(RoleScreen(role_id=100, screen_no="4", role_name="Buyer"))
        with self.assertRaises(AccessDenied):
            officer.worklist(self.session, NOW, OfficerFilters())
        with self.assertRaises(AccessDenied):
            officer.details(self.session, NOW, "task-open")

    def test_officer_filters_order_and_paging(self) -> None:
        self.officer_scope("IC Officer")
        for key, cost, age in (("a", "10", 9), ("b", "10", 10), ("c", "150", 7),
                               ("d", "12", 9), ("e", "10", 9)):
            self.line(key, cost, age, vendor="W" if key == "c" else "V")
            self.version(key, "In Progress" if key == "c" else "Assigned", due=-1 if key == "c" else 0)
        def page(**filters: object):
            return officer.worklist(self.session, NOW, OfficerFilters(**filters))

        self.assertEqual([row.po_id for row in page(page_size=2).records], ["d", "b"])
        self.assertEqual([row.po_id for row in page(page=2, page_size=2).records], ["a", "e"])
        self.assertEqual(len(page(page_size=1).eligible), 5)
        self.assertEqual(page(deadline="today").total, 4)
        self.assertEqual(page(deadline="overdue", due_date=TODAY - DAY, search="Appels",
                              categories=["F"], vendors=["W"], actions=["Markdown"],
                              alerts=["Medium"], statuses=["In Progress"]).total, 1)
        self.assertEqual(page(search="task-c").total, 1)
        for field, value in (("categories", ["D"]), ("vendors", ["missing"]), ("actions", ["Dump"]),
                             ("due_date", TODAY + DAY), ("statuses", ["Assigned"]), ("alerts", ["High"])):
            self.assertEqual(page(deadline="overdue", **{field: value}).total, 0)

    def execution(self, key: str, status: str = "In Progress", action: str = "Markdown",
                  elapsed: int = 10, rsc: str = "A") -> OfficerChange:
        self.line(key, "100", elapsed, rsc=rsc).qty_received = 12
        self.version(key, "Assigned", 8, due=-1)
        if status == "In Progress":
            self.version(key, status, 9, due=-1)
        for row in self.session.scalars(select(TaskVersion).where(TaskVersion.task_id == "task-" + key)):
            row.action_type = action
            row.action_details = 25 if action == "Markdown" else None
        self.session.commit()
        return OfficerChange(
            task_id="task-" + key, updated_at=NOW.replace(hour=8 if status == "Assigned" else 9),
            status=status, target="In Progress" if status == "Assigned" else "Completed",
            comment=None if status == "Assigned" else "Done",
        )

    def test_officer_completion_outcomes_and_replay(self) -> None:
        self.officer_scope()
        changes = [self.execution(str(i), action=action, elapsed=15 if action == "Dump" else 10)
                   for i, action in enumerate(("Vendor Return", "Markdown", "Donate", "Dump"))]
        officer.execute(self.session, OfficerBatch(changes=changes), lambda: NOW)
        with self.assertRaises(buyer.TaskConflict):
            officer.execute(self.session, changes[0], lambda: NOW + DAY)
        self.session.info["subject"] = "buyer"
        inbox = notifications.inbox(self.session, NotificationFilters())
        self.assertEqual(inbox.total, 4)
        self.assertTrue(all(item.task_status == "Completed" and item.navigation_task_id is None
                            and item.sender_user_id == "officer" for item in inbox.records))
        self.assertEqual(self.page(task_id=changes[0].task_id).total, 0)
        self.session.info["subject"] = "officer"
        for i, recovered in enumerate((100, 75, 0, 0)):
            completed = self.session.get(TaskVersion, (changes[i].task_id, NOW))
            self.assertEqual((completed.buyer_user_id, completed.executed_user_id), ("buyer", "officer"))
            po = self.session.get(PurchaseOrder, str(i))
            self.assertEqual((po.qty, po.inventory_cost, po.qty_received), (0, 0, 12))
            detail = view_task(self.session, changes[i].task_id, TODAY, ZONE)
            self.assertEqual(detail.product.quantity, 5)
            outcome = detail.financial_outcome
            self.assertEqual((outcome.cost_at_risk, outcome.value_recovered, outcome.shrink),
                             (100, recovered, 100 - recovered))
            self.assertEqual([e.status for e in detail.action_history], ["Completed", "In Progress", "Assigned"])
            self.assertEqual(detail.action_history[0].user_name, "Officer")
        self.assertEqual(officer.worklist(self.session, NOW, OfficerFilters()).total, 0)

    def test_officer_start_stale_and_comment(self) -> None:
        self.officer_scope("IC Officer")
        change = self.execution("a", "Assigned")
        with self.assertRaises(ValueError):
            officer.execute(self.session, change.model_copy(update={"target": "Completed"}), lambda: NOW)
        officer.execute(self.session, change, lambda: NOW)
        with self.assertRaises(buyer.TaskConflict):
            officer.execute(self.session, change, lambda: NOW + DAY)
        change.updated_at = NOW
        change.status = "In Progress"
        for target in ("Completed", "In Progress"):
            change.target = target
            with self.assertRaises(ValueError):
                officer.execute(self.session, change, lambda: NOW + DAY)
        change.comment = "Expired"
        officer.execute(self.session, change, lambda: NOW + DAY)
        rows = list(self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
        self.assertTrue(all((r.buyer_user_id, r.executed_user_id) == ("buyer", "officer") for r in rows[1:]))
        self.assertEqual([r.status for r in rows], ["Assigned", "In Progress", "In Progress"])
        self.assertEqual((rows[-1].executed_user_id, rows[-1].comment, rows[-1].action_type),
                         ("officer", "Expired", "Markdown"))

    def test_officer_atomic_expiry_and_scope(self) -> None:
        self.officer_scope()
        valid = self.execution("valid")
        expired = self.execution("expired", elapsed=11)
        denied = self.execution("denied", rsc="B")
        for action, age in (("Donate", 15), ("Vendor Return", 11)):
            with self.assertRaises(ValueError):
                officer.execute(self.session, self.execution(action, action=action, elapsed=age), lambda: NOW)
        with self.assertRaises(buyer.TaskConflict):
            officer.execute(self.session, denied, lambda: NOW)
        with self.assertRaises(ValueError):
            officer.execute(self.session, OfficerBatch(changes=[valid, expired]), lambda: NOW)
        self.assertEqual(self.session.get(PurchaseOrder, "valid").qty, 5)
        self.assertEqual(officer.details(self.session, NOW, valid.task_id).item.status, "In Progress")
        self.session.rollback()
        start = self.execution("start", "Assigned", elapsed=11)
        with self.assertRaises(ValueError):
            officer.execute(self.session, start, lambda: NOW)
        for batch in ([valid, valid], [valid, start], [valid.model_copy(update={"target": "In Progress"})]):
            with self.assertRaises(ValueError):
                OfficerBatch(changes=batch)
        with self.assertRaises(ValueError):
            OfficerChange.model_validate({**valid.model_dump(), "qty": 8})

    def test_master_vendors_are_independent_of_scope(self) -> None:
        self.session.add(Vendor(vendor_id="Z", vendor_name="Apple"))
        self.line("x", rsc="C", vendor="W")
        self.version("x", "Assigned")
        expected = ["Z", "V", "W"]
        self.assertEqual(list(self.page(categories=["D"]).vendors), expected)
        self.assertEqual(list(buyer.insights(self.session, NOW, Scope()).vendors), expected)
        self.officer_scope()
        page = officer.worklist(self.session, NOW, OfficerFilters(vendors=["W"]))
        self.assertEqual(list(page.vendors), expected)
        self.assertEqual(page.total, 0)

    def test_officer_later_version_and_role(self) -> None:
        self.officer_scope()
        change = self.execution("race")
        self.version("race", "In Progress", 11)
        self.session.commit()
        with self.assertRaises(buyer.TaskConflict):
            officer.execute(self.session, change, lambda: NOW)
        self.session.info["subject"] = "buyer"
        with self.assertRaises(AccessDenied):
            officer.execute(self.session, change, lambda: NOW)
        self.assertEqual(self.session.get(PurchaseOrder, "race").qty, 5)

    def test_officer_rollback_after_flush(self) -> None:
        self.officer_scope()
        changes = [self.execution("a"), self.execution("b")]

        def fail_after_flush(session: Session, context: object) -> None:
            raise RuntimeError("Simulated database failure")

        event.listen(self.session, "after_flush", fail_after_flush, once=True)
        with self.assertRaises(RuntimeError):
            officer.execute(self.session, OfficerBatch(changes=changes), lambda: NOW)
        self.assertIsNone(self.session.scalar(select(Notification)))
        for key in ("a", "b"):
            po = self.session.get(PurchaseOrder, key)
            self.assertEqual((po.qty, po.inventory_cost), (5, 100))
        self.assertEqual(len(list(self.session.scalars(select(TaskVersion)))), 4)

    def test_generated_ids_survive_dispatch_and_completion(self) -> None:
        self.officer_scope()
        for key in ("PO0000123", "PO0000124"):
            self.line(key).qty_received = 12
        self.session.commit()
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW).created, 2)
        ids = list(self.session.scalars(select(TaskVersion.task_id)))
        self.assertEqual(len(set(ids)), 2)
        for task_id in ids:
            self.assertTrue(task_id.startswith("TSK-"))
            self.assertEqual(UUID(task_id[4:]).version, 4)
        self.session.rollback()
        task_id = ids[0]
        minute = timedelta(minutes=1)
        self.session.info["subject"] = "buyer"
        self.save(TaskChange(task_id=task_id, updated_at=NOW, status="Pending",
                             officer_id="officer", due_date=TODAY, action="Vendor Return"),
                  now=NOW + minute)
        self.session.info["subject"] = "officer"
        for index, (status, target) in enumerate(
            [("Assigned", "In Progress"), ("In Progress", "Completed")], start=1
        ):
            change = OfficerChange(task_id=task_id, updated_at=NOW + index * minute,
                                   status=status, target=target, comment="Checked")
            officer.execute(self.session, change, lambda: NOW + (index + 1) * minute)
        statuses = self.session.scalars(select(TaskVersion.status).where(
            TaskVersion.task_id == task_id).order_by(TaskVersion.updated_at))
        self.assertEqual(list(statuses), ["Pending", "Assigned", "In Progress", "Completed"])

    def test_generation_and_refresh(self) -> None:
        self.officer_scope()
        self.line("medium", elapsed=7).vendor_return_allowed = False
        self.line("high")
        self.line("low", elapsed=6)
        self.line("future", elapsed=-1)
        self.line("zero", qty=0)
        self.line("unmapped", rsc="B")
        for key, status in (("sent", "Assigned"), ("busy", "In Progress"), ("done", "Completed")):
            self.line(key)
            self.version(key, status)
        self.session.commit()
        result = generate_pending_tasks(self.session, lambda: NOW)
        self.assertEqual((result.evaluated, result.created, result.errors), (7, 2, 1))
        again = generate_pending_tasks(self.session, lambda: NOW + timedelta(minutes=1))
        self.assertEqual(again.created + again.refreshed, 0)
        rows = list(self.session.scalars(select(TaskVersion).where(TaskVersion.po_id == "medium")))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.action_type, row.action_details, row.executed_user_id), ("Markdown", None, None))
        self.assertEqual((row.buyer_user_id, row.officer_user_id), ("buyer", "officer"))
        original = row.task_id
        self.session.get(PurchaseOrder, "medium").qty = 3
        self.session.commit()
        self.session.expunge_all()
        changed = generate_pending_tasks(self.session, lambda: NOW + 2 * DAY)
        self.assertGreaterEqual(changed.refreshed, 1)
        rows = list(self.session.scalars(select(TaskVersion).where(TaskVersion.task_id == original)
                                         .order_by(TaskVersion.updated_at)))
        self.assertEqual([(r.qty, r.action_type) for r in rows], [(5, "Markdown"), (3, "Markdown")])
        self.assertEqual(len(list(self.session.scalars(select(TaskVersion).where(
            TaskVersion.po_id.in_(["sent", "busy", "done"]))))), 3)

    def test_exposure_window_and_combined_deadlines(self) -> None:
        for key, days, due in (("past", -1, -1), ("now", 0, 0), ("six", 6, 1), ("seven", 7, 1)):
            po = self.line(key, "10", elapsed=14)
            po.stop_sell_date = TODAY + days * DAY
            po.code_date = TODAY + 10 * DAY
            self.version(key, "Assigned", due=due)
        self.assertEqual(self.page().projected, 20)
        self.assertEqual(self.page(alerts=["Medium"]).projected, 10)
        self.assertEqual(self.page(deadline="overdue").projected, 20)
        self.assertEqual(self.page(deadline="both").total, 2)
        self.officer_scope()
        self.assertEqual(officer.worklist(self.session, NOW, OfficerFilters(deadline="both")).total, 2)

    def test_live_balance_snapshots_and_zero_completion(self) -> None:
        self.officer_scope()
        change = self.execution("balance", "Assigned")
        po = self.session.get(PurchaseOrder, "balance")
        po.qty, po.inventory_cost = 2, Decimal("40")
        self.session.commit()
        officer.execute(self.session, change, lambda: NOW)
        po = self.session.get(PurchaseOrder, "balance")
        po.qty, po.inventory_cost = 0, Decimal("0")
        self.session.commit()
        change.status, change.target, change.updated_at, change.comment = "In Progress", "Completed", NOW, "Empty"
        officer.execute(self.session, change, lambda: NOW + timedelta(minutes=1))
        rows = self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at))
        self.assertEqual([(r.qty, r.inventory_cost) for r in rows], [(5, 100), (2, 40), (0, 0)])
        outcome = view_task(self.session, change.task_id, TODAY, ZONE).financial_outcome
        self.assertEqual((outcome.value_recovered, outcome.shrink), (0, 0))

    def test_generation_ambiguous_mapping_and_manual_runner(self) -> None:
        from scripts import generate_pending_tasks as runner

        self.officer_scope()
        self.line("ambiguous")
        self.session.add_all([
            ICTUser(user_id="other", role_id=101, user_name="Other"),
            UserCategory(user_id="other", category_id="F", is_active=True),
            UserRSC(user_id="other", rsc_number="A"),
        ])
        self.session.commit()
        with patch.object(runner, "ict_session_factory", return_value=self.session), patch.object(
            runner, "dispose_engines"
        ) as dispose, patch("builtins.print") as output, patch.object(runner, "datetime") as clock:
            clock.now.return_value = NOW
            self.assertEqual(runner.main(), 1)
            self.assertIn("created=0 refreshed=0 skipped=0 errors=1", output.call_args_list[0].args[0])
            self.assertEqual(output.call_args.args[0], "ambiguous_officer=1")
            dispose.assert_called_once()
        self.assertIsNone(self.session.scalar(select(TaskVersion)))

    def test_buyer_inventory_changes_between_edits(self) -> None:
        change, = self.prepare_changes("edited")
        for minute, qty in enumerate((4, 3, 2)):
            po = self.session.get(PurchaseOrder, "edited")
            po.qty, po.inventory_cost = qty, Decimal(qty * 7)
            self.session.commit()
            now = NOW + timedelta(minutes=minute)
            self.save(change, now=now)
            change.updated_at = now
            change.status = "Assigned"
            change.comment = "Updated"
        versions = self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at))
        self.assertEqual([(v.qty, v.inventory_cost) for v in versions],
                         [(5, Decimal("10.25")), (4, 28), (3, 21), (2, 14)])

    def test_generation_permanent_owner_and_alert_changes_only(self) -> None:
        self.officer_scope()
        self.session.add_all([
            ICTUser(user_id="cover", role_id=100, category_id="D", user_name="Cover"),
            UserCategory(user_id="cover", category_id="F", is_active=True),
            UserRSC(user_id="cover", rsc_number="A"),
            ReallocationRequest(request_id="temporary", requester_user_id="cover", category_id="F",
                                action_status="Approved", from_date=TODAY, till_date=TODAY + 5 * DAY),
        ])
        self.line("line", elapsed=7)
        self.session.commit()
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW).created, 1)
        po = self.session.get(PurchaseOrder, "line")
        po.qty, po.inventory_cost, po.vendor_return_allowed = 3, Decimal("8.25"), False
        self.session.commit()
        same = generate_pending_tasks(self.session, lambda: NOW + DAY)
        self.assertEqual((same.skipped, same.errors, same.refreshed), (1, 0, 0))
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW + 2 * DAY).refreshed, 1)
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW + 4 * DAY).refreshed, 1)
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW + 4 * DAY).skipped, 1)
        rows = list(self.session.scalars(select(TaskVersion).order_by(TaskVersion.updated_at)))
        self.assertEqual(len({row.task_id for row in rows}), 1)
        self.assertEqual([(r.alert_type, r.action_type) for r in rows],
                         [("Medium", "Vendor Return"), ("High", "Markdown"), ("Medium", "Donate")])
        self.assertTrue(all(r.buyer_user_id == "buyer" and r.executed_user_id is None
                            and r.action_details is None for r in rows))
        self.assertEqual((rows[1].qty, rows[1].inventory_cost, rows[1].due_date),
                         (3, Decimal("8.25"), TODAY + 3 * DAY))
        self.assertEqual((po.qty, po.inventory_cost), (3, Decimal("8.25")))

    def test_generation_missing_and_ambiguous_permanent_buyers(self) -> None:
        self.officer_scope()
        self.line("line")
        self.session.get(ICTUser, "buyer").category_id = "D"
        self.session.commit()
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW).reasons, {"missing_buyer": 1})
        self.session.get(ICTUser, "buyer").category_id = "F"
        self.session.add_all([ICTUser(user_id="second", role_id=100, category_id="F", user_name="Second"),
                              UserRSC(user_id="second", rsc_number="A")])
        self.session.commit()
        self.assertEqual(generate_pending_tasks(self.session, lambda: NOW).reasons, {"ambiguous_buyer": 1})
        self.assertIsNone(self.session.scalar(select(TaskVersion)))
