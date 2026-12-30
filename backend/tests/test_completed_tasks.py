import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.features.access import AccessDenied
from app.features.completed_tasks import list_tasks, view_task
from app.models import (
    Article, ICTUser, PurchaseOrder, ReallocationRequest, RoleScreen,
    TaskVersion, UserCategory, UserRSC, Vendor,
)
from app.schemas.completed_tasks import TaskFilters

TODAY = date(2026, 12, 15)
ZONE = ZoneInfo("Asia/Kolkata")


class CompletedTasksTests(unittest.TestCase):
    def setUp(self) -> None:

        # Only the column layout is needed here. PostgreSQL checks use dialect-specific syntax.
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "buyer"
        self.addCleanup(self.session.close)
        conn = self.session.connection()
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        conn.connection.driver_connection.create_function("timezone", 2, lambda zone, value: value)
        for model in (
            Article, ICTUser, PurchaseOrder, ReallocationRequest, RoleScreen,
            TaskVersion, UserCategory, UserRSC, Vendor,
        ):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            conn.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        for number, (user, role) in enumerate((
            ("buyer", "Buyer"), ("qc", "QC Officer"), ("ic", "IC Officer"),
        )):
            self.session.add_all([
                ICTUser(user_id=user, user_name=user, role_id=number, category_id="fruit"),
                RoleScreen(role_id=number, role_name=role, screen_no="3"),
                UserCategory(user_id=user, category_id="fruit", is_active=True),
                UserRSC(user_id=user, rsc_number="east"),
            ])
        self.session.add_all([
            Article(article_id="A10", article_description="Apple", category_id="fruit"),
            Article(article_id="B20", article_description="Pear", category_id="fruit"),
            Article(article_id="X", article_description="Other", category_id="other"),
            Vendor(vendor_id="v", vendor_name="Vendor"),
            PurchaseOrder(
                rsc_number_article_id__po_id="line", vendor_id="v", location="cold",
                stop_sell_date=TODAY, code_date=TODAY + timedelta(days=3),
                po_scheduled_date=TODAY, po_date_received=TODAY,
                vendor_return_allowed=True, qty=0, inventory_cost=Decimal(0),
            ),
        ])

    def version(
        self, key: str, day: int = 0, hour: int = 12, status: str = "Completed",
        action: str = "Vendor Return", cost: str = "9", **changes: object,
    ) -> None:
        when = datetime(2026, 12, 15, hour) + timedelta(days=day)
        values = dict(
            task_id=key, updated_at=when, status=status, due_date=TODAY, qty=4,
            action_type=action, inventory_cost=Decimal(cost), alert_type="High",
            article_id="A10", rsc_number="east", po_id="po", buyer_user_id="other",
            officer_user_id="qc", executed_user_id="qc", rsc_number_article_id__po_id="line",
        )
        self.session.add(TaskVersion(**(values | changes)))

    def ids(self, **params: object) -> list[str]:
        page = list_tasks(self.session, TaskFilters(**params), TODAY, ZONE)
        return [row.task_id for row in page.records]

    def test_latest_status_and_completion_event(self) -> None:
        self.version("a", day=-2)
        self.version("a", cost="100")
        self.version("b", day=-1)
        self.version("b", status="In Progress")
        self.version("c", alert_type="Low")
        page = list_tasks(self.session, TaskFilters(), TODAY, ZONE)
        self.assertEqual(page.total, 1)
        self.assertEqual(page.records[0].task_id, "a")
        self.assertEqual(page.records[0].completed_date, TODAY - timedelta(days=2))
        self.assertEqual(page.records[0].value_recovered, Decimal("9.00"))
        self.assertIsNone(view_task(self.session, "c", TODAY, ZONE))

    def test_future_versions_excluded_for_buyer_and_officers(self) -> None:
        cutoff = datetime(2026, 12, 15, 15)
        for officer in ("qc", "ic"):
            self.version(officer, officer_user_id=officer)
            self.version(officer, day=1, status="In Progress", officer_user_id=officer)
            self.version("future-" + officer, day=1, officer_user_id=officer)
        for user, total in (("buyer", 2), ("qc", 1), ("ic", 1)):
            self.session.info["subject"] = user
            page = list_tasks(self.session, TaskFilters(), TODAY, ZONE, cutoff)
            self.assertEqual(page.total, total)
            self.assertIsNone(view_task(self.session, "future-qc", TODAY, ZONE, cutoff=cutoff))

    def test_inclusive_defaults_follow_business_date(self) -> None:
        instant = datetime(2026, 12, 31, 18, 30, tzinfo=UTC).astimezone(ZONE)
        page = list_tasks(self.session, TaskFilters(), instant.date(), ZONE, instant)
        self.assertEqual((page.default_from_date, page.default_to_date), (date(2026, 12, 3), date(2027, 1, 1)))
        self.version("today")
        self.version("older", day=-1)
        with patch.object(inventory_rules.reporting_defaults, "completed_task_days", 1):
            self.assertEqual(self.ids(), ["today"])
            manual = list_tasks(self.session, TaskFilters(to_date=TODAY), TODAY, ZONE)
            self.assertEqual(manual.total, 2)
            self.assertEqual((manual.default_from_date, manual.default_to_date), (TODAY, TODAY))

    def test_filters_and_calendar_boundaries(self) -> None:
        start = TODAY - timedelta(days=29)
        self.version("a", day=-29, hour=0)
        self.version("b", hour=23, article_id="B20", action="Dump", alert_type="Medium")
        self.version("c", day=-30)
        self.assertEqual(self.ids(), ["b", "a"])
        self.assertEqual(self.ids(from_date=TODAY), ["b"])
        self.assertEqual(self.ids(to_date=start), ["a", "c"])
        self.assertEqual(self.ids(article_search="a10"), ["a"])
        self.assertEqual(self.ids(article_search="PEa"), ["b"])
        self.assertEqual(self.ids(article_search="%"), [])
        self.assertEqual(self.ids(action_types=["Dump"]), ["b"])
        self.assertEqual(self.ids(alert_types=["High"]), ["a"])
        self.assertEqual(self.ids(
            from_date=start, to_date=TODAY, alert_types=["Medium", "High"],
            action_types=["Dump", "Donate"], article_search="b20",
        ), ["b"])

    def test_article_id_typo_and_relevance_across_pages(self) -> None:
        self.session.add_all([
            Article(article_id="ART012", article_description="Apple Juice", category_id="fruit"),
            Article(article_id="ART030", article_description="Apples", category_id="fruit"),
        ])
        self.version("first", hour=9)
        self.version("partial", hour=10, article_id="ART012")
        self.version("other", hour=11, article_id="ART030")
        self.assertEqual(self.ids(article_search="art021"), ["partial"])
        self.assertEqual(self.ids(article_search="apple", page=1, page_size=1), ["first"])
        self.assertEqual(self.ids(article_search="apple", page=2, page_size=1), ["other"])

    def test_article_typo_respects_filters_and_scope(self) -> None:
        self.version("visible")
        self.version("unrelated", article_id="B20")
        self.version("outside", rsc_number="outside")
        for term in ("ApPle", "appl", "appel", "aple", "applle", "applx"):
            self.assertEqual(self.ids(article_search=term), ["visible"])
        self.assertEqual(self.ids(article_search="apxzz"), [])
        self.assertEqual(self.ids(article_search="appel", rscs=["west"]), [])

    def test_numeric_sort_before_paging(self) -> None:
        for key, price in (("a", "9"), ("b", "100"), ("c", "9")):
            self.version(key, cost=price)
        self.assertEqual(self.ids(sort_by="value_recovered"), ["b", "a", "c"])
        self.assertEqual(self.ids(sort_by="value_recovered", sort_order="asc"), ["a", "c", "b"])
        self.assertEqual(self.ids(sort_by="value_recovered", page_size=1, page=2), ["a"])
        empty = list_tasks(self.session, TaskFilters(page=8, page_size=1), TODAY, ZONE)
        self.assertEqual((empty.total, empty.records), (3, []))

    def test_financial_outcomes(self) -> None:
        for index, (action, day, recovered, loss) in enumerate([
            ("Markdown", 0, "7.50", "2.50"), ("Vendor Return", 0, "10.00", "0.00"),
            ("Donate", 0, "0.00", "10.00"), ("Dump", 0, "0.00", "10.00"),
            ("Markdown", 1, "0.00", "10.00"), ("Vendor Return", 1, "0.00", "10.00"),
        ]):
            self.version(str(index), action=action, day=day, cost="10", action_details=25)
            outcome = view_task(self.session, str(index), TODAY, ZONE).financial_outcome
            self.assertEqual((str(outcome.value_recovered), str(outcome.shrink)), (recovered, loss))
        self.version("half", action="Markdown", cost="1.01", action_details=50)
        result = view_task(self.session, "half", TODAY, ZONE)
        self.assertEqual(result.financial_outcome.value_recovered, Decimal("0.51"))

    def test_rsc_options_and_filtering_before_pagination(self) -> None:
        self.session.add(UserRSC(user_id="buyer", rsc_number="west"))
        self.version("a")
        self.version("b", rsc_number="west")
        self.version("c", rsc_number="west", alert_type="Medium")
        self.version("d", rsc_number="outside")
        page = list_tasks(self.session, TaskFilters(rscs=["west"], page_size=1), TODAY, ZONE)
        self.assertEqual(page.rsc_options, ["east", "west"])
        self.assertEqual((page.total, page.records[0].task_id), (2, "b"))
        self.assertEqual(self.ids(rscs=["east", "west"], alert_types=["High"]), ["a", "b"])
        self.assertEqual(self.ids(rscs=["west"], alert_types=["Medium"]), ["c"])
        self.assertEqual(self.ids(rscs=["outside"]), [])
        self.assertEqual(self.ids(rscs=[]), ["a", "b", "c"])

    def test_officer_rsc_options_do_not_expand_with_filters(self) -> None:
        self.version("a", rsc_number="west")
        for officer in ("qc", "ic"):
            self.session.info["subject"] = officer
            page = list_tasks(self.session, TaskFilters(rscs=["west"]), TODAY, ZONE)
            self.assertEqual(page.rsc_options, ["east"])
            self.assertEqual(page.total, 0)

    def test_scope_and_missing_identity(self) -> None:
        self.version("a")
        self.version("b", officer_user_id="ic")
        self.version("c", article_id="X")
        self.version("d", rsc_number="west")
        self.assertEqual(self.ids(), ["a", "b"])
        self.session.info["subject"] = "ic"
        self.assertEqual(self.ids(), ["b"])
        self.assertIsNone(view_task(self.session, "a", TODAY, ZONE))
        self.session.info["subject"] = "qc"
        self.assertEqual(self.ids(), ["a"])
        self.session.info["subject"] = "unknown"
        with self.assertRaises(AccessDenied):
            self.ids()
        self.session.info.pop("subject")
        with self.assertRaises(AccessDenied):
            self.ids()

    def test_temporary_category_requires_current_coverage(self) -> None:
        self.version("covered", article_id="X")
        self.session.add(UserCategory(user_id="buyer", category_id="other", is_active=True))
        self.session.add(ReallocationRequest(
            request_id="expired", requester_user_id="buyer", category_id="other",
            from_date=TODAY - timedelta(days=5), till_date=TODAY - timedelta(days=1),
            action_status="Approved",
        ))
        self.assertEqual(self.ids(), [])
        self.session.add(ReallocationRequest(
            request_id="active", requester_user_id="buyer", category_id="other",
            from_date=TODAY, till_date=TODAY, action_status="Approved",
        ))
        self.assertEqual(self.ids(), ["covered"])

    def test_unresolved_financial_inputs(self) -> None:
        self.version("missing", action="Markdown", action_details=None)
        outcome = view_task(self.session, "missing", TODAY, ZONE).financial_outcome
        self.assertIsNone(outcome.value_recovered)
        self.assertIsNone(outcome.shrink)

    def test_revised_completion_and_officer_comment(self) -> None:
        self.version("a", hour=6, status="Assigned", executed_user_id="buyer")
        self.version("a", hour=7, status="Assigned", comment="Awaiting revision")
        self.version("a", hour=8, status="Assigned", action="Dump", executed_user_id="buyer")
        self.version("a", hour=9, status="In Progress", action="Dump")
        self.version("a", action="Dump")
        detail = view_task(self.session, "a", TODAY, ZONE)
        self.assertEqual(detail.action_history[-2].attribution, "recorded")
        self.assertEqual(detail.financial_outcome.action_type, "Dump")
        self.assertEqual(detail.financial_outcome.value_recovered, 0)
        self.assertEqual(detail.financial_outcome.shrink, 9)

    def test_history_and_attribution(self) -> None:
        self.version("a", hour=6, status="Pending")
        self.version("a", hour=7, status="Assigned", executed_user_id=None)
        self.version("a", hour=8, status="In Progress", comment="first")
        self.version("a", hour=9, status="In Progress", executed_user_id="buyer",
                     action="Markdown", action_details=25, comment="second",
                     due_date=TODAY + timedelta(days=1))
        self.version("a", executed_user_id="buyer")
        detail = view_task(self.session, "a", TODAY, ZONE)
        self.assertEqual(detail.product.quantity, 4)
        self.assertEqual(detail.location_and_vendor.vendor_name, "Vendor")
        events = detail.action_history
        self.assertEqual([e.status for e in events], ["Completed", "In Progress", "In Progress", "Assigned"])
        self.assertEqual([e.attribution for e in events], ["invalid", "recorded", "recorded", "missing"])
        self.assertIsNone(events[0].user_name)
        self.assertIsNone(events[-1].user_name)
        self.assertEqual(events[1].role_name, "Buyer")
        self.assertEqual(events[1].comment, "second")
        self.assertEqual(events[1].changed_fields, ["due_date", "action_type", "markdown_percentage"])

    def test_invalid_parameters(self) -> None:
        for params in (
            {"from_date": TODAY, "to_date": TODAY - timedelta(days=1)},
            {"page": 0}, {"page_size": 101}, {"sort_by": "cost_at_risk"},
            {"sort_order": "sideways"}, {"alert_types": ["Low"]}, {"user_id": "other"},
        ):
            with self.assertRaises(ValidationError):
                TaskFilters(**params)
