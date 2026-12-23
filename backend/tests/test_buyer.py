import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.features import buyer
from app.features.completed_tasks import AccessDenied, list_tasks
from app.models import (
    Article, Category, ICTUser, PurchaseOrder, ReallocationRequest, RoleScreen,
    TaskVersion, UserCategory, UserRSC, Vendor,
)
from app.repositories import buyer as repository
from app.rules.buyer import alert_type
from app.schemas.buyer import ReviewRequest, Scope, TaskChange, TaskChanges, WorklistFilters
from app.schemas.completed_tasks import TaskFilters

ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 23, 12, tzinfo=ZONE)
TODAY = NOW.date()
DAY = timedelta(days=1)


class BuyerTests(unittest.TestCase):
    def setUp(self) -> None:
        identity = patch.multiple(settings, app_env="local", dev_user_id="buyer")
        identity.start()
        self.addCleanup(identity.stop)
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        # SQLite discards timezone offsets when returning task timestamps.
        @event.listens_for(self.session, "loaded_as_persistent")
        def restore_zone(session: Session, instance: object) -> None:
            if isinstance(instance, TaskVersion):
                instance.updated_at = instance.updated_at.replace(tzinfo=ZONE)

        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        connection.connection.driver_connection.create_function("timezone", 2, lambda zone, value: value)
        for model in (Article, Category, ICTUser, PurchaseOrder, ReallocationRequest, RoleScreen,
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
        settings.dev_user_id = "officer"
        with self.assertRaises(AccessDenied):
            self.page()

    def test_alert_boundaries_and_inventory_without_tasks(self) -> None:
        for day, expected in ((-1, None), (6, "Low"), (7, "Medium"), (8, "Medium"),
                              (9, "High"), (10, "High"), (11, "Medium")):
            self.assertEqual(alert_type(self.line(str(day), elapsed=day), TODAY), expected)
        self.version("6")
        self.line("empty", qty=0)
        self.version("empty")
        self.assertEqual(self.page().total, 0)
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
        self.assertEqual((first.at_risk, first.critical, first.pending, first.projected), (140, 4, 5, 21))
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
        self.assertTrue(all(r.executed_user_id == "buyer" for r in rows[2:]))
        self.assertEqual(buyer.details(self.session, NOW, first.task_id, []).action_history[0].status, "Assigned")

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
