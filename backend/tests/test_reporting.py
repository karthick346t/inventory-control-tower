import unittest
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.inventory_config import inventory_rules
from app.features.reporting import ReportingError, refresh_leadership, refresh_vendors
from app.models import Article, LeadershipSnapshot, PurchaseOrder, TaskVersion, VendorPerformance
from app.rules.vendor_performance import monthly_performance
from scripts.refresh_reporting import run_reports

ZONE = ZoneInfo(inventory_rules.business_clock.local_timezone)
NOW = datetime(2026, 12, 10, 12, tzinfo=ZONE)
DAY = timedelta(days=1)


class ReportingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        connection = self.db.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (Article, PurchaseOrder, TaskVersion, LeadershipSnapshot, VendorPerformance):
            table = model.__table__
            fields = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            keys = ", ".join(col.name for col in table.primary_key)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({fields}, PRIMARY KEY ({keys}))")
        event.listen(self.db, "loaded_as_persistent", self.restore_zone)

    @staticmethod
    def restore_zone(session: Session, row: object) -> None:
        if isinstance(row, TaskVersion):
            row.updated_at = row.updated_at.replace(tzinfo=ZONE)

    def line(self, key: str, at: datetime = NOW, category: str = "C", rsc: str = "R") -> PurchaseOrder:
        self.db.add(Article(article_id=key, category_id=category))
        po = PurchaseOrder(
            rsc_number_article_id__po_id=key, article_id=key, vendor_id="V", rsc_number=rsc,
            po_date_received=at.date(), po_scheduled_date=at.date(), qty_received=10, qty=5,
            inventory_cost=Decimal("50"), stop_sell_date=at.date() + 10*DAY,
            code_date=at.date() + 15*DAY, vendor_return_allowed=True,
        )
        self.db.add(po)
        return po

    def complete(self, key: str, action: str, at: datetime = NOW, qty: int = 8) -> TaskVersion:
        task = TaskVersion(
            task_id=key, rsc_number_article_id__po_id=key, status="Completed",
            updated_at=at, alert_type="High", action_type=action,
            action_details=25 if action == "Markdown" else None,
            qty=qty, inventory_cost=Decimal("100"),
        )
        self.db.add(task)
        return task

    def test_vendor_weighting_missed_days_and_rerun(self) -> None:
        self.line("a")
        self.complete("a", "Dump")
        self.assertEqual(refresh_vendors(self.db, NOW).saved, 1)
        later = NOW + 5*DAY
        for key in ("b", "c", "d"):
            po = self.line(key, later - DAY, category="D")
            po.po_scheduled_date -= 4*DAY
            self.complete(key, "Markdown", later - DAY)
        self.line("future", later + DAY)
        self.complete("future", "Dump", later + DAY)
        self.line("other", later, rsc="S")
        self.complete("other", "Vendor Return", later)
        for _ in range(2):
            self.assertEqual(refresh_vendors(self.db, later).saved, 2)
        rows = list(self.db.scalars(select(VendorPerformance).order_by(
            VendorPerformance.date, VendorPerformance.rsc_number)))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].dump_pct, 80)
        self.assertEqual((rows[1].total_po, rows[1].on_time_delivery_pct, rows[1].dump_pct), (4, 85, 20))
        self.assertEqual(rows[2].vendor_return_pct, 80)

    def test_missing_means_invalid_denominator_and_no_new_receipts(self) -> None:
        po = self.line("a")
        event = self.complete("a", "Donate", qty=0)
        self.assertEqual(monthly_performance([po], [event], NOW.date())["V", "R"].completed_tasks, 0)
        self.assertEqual(refresh_vendors(self.db, NOW).issues["missing_mean"], 1)
        event.qty = 8
        po.qty_received = 0
        self.assertEqual(refresh_vendors(self.db, NOW).issues["invalid_input"], 1)
        po.qty_received = 10
        self.assertEqual(refresh_vendors(self.db, NOW).saved, 1)
        prior = self.db.scalar(select(VendorPerformance))
        prior.total_po = 15
        prior.on_time_delivery_pct = 71
        self.assertEqual(refresh_vendors(self.db, NOW + DAY).saved, 1)
        self.assertEqual(self.db.get(VendorPerformance, ("V", NOW.date(), "R")).total_po, 15)
        current = self.db.get(VendorPerformance, ("V", (NOW + DAY).date(), "R"))
        self.assertEqual((current.total_po, current.on_time_delivery_pct), (15, 71))

    def test_delivery_baseline_and_monthly_task_cohort(self) -> None:
        self.line("a")
        self.complete("a", "Dump")
        refresh_vendors(self.db, NOW)
        prior = self.db.scalar(select(VendorPerformance))
        prior.total_po, prior.on_time_delivery_pct, prior.dump_pct = 3, 90, 1
        later = NOW + 5 * DAY
        self.line("b", later - DAY).qty = 0
        self.complete("b", "Markdown", later)
        for _ in range(2):
            refresh_vendors(self.db, later)
        row = self.db.get(VendorPerformance, ("V", later.date(), "R"))
        # (3 * 90 + 100) / 4 = 92.5. Score uses 92.5 before storage rounding.
        self.assertEqual((row.total_po, row.on_time_delivery_pct, row.dump_pct, row.performance_score),
                         (4, 93, 40, 88))
        self.assertEqual((prior.total_po, prior.on_time_delivery_pct), (3, 90))
        january = NOW.replace(year=2027, month=1, day=1)
        self.line("c", january)
        self.complete("c", "Donate", january)
        refresh_vendors(self.db, january)
        reset = self.db.get(VendorPerformance, ("V", january.date(), "R"))
        self.assertEqual((reset.total_po, reset.on_time_delivery_pct, reset.dump_pct, reset.donate_pct),
                         (1, 100, 0, 80))

    def test_inventory_and_completion_grain(self) -> None:
        for key, action in enumerate(("Vendor Return", "Markdown", "Donate", "Dump")):
            po = self.line(str(key), NOW - 2*DAY)
            po.qty = 0
            po.inventory_cost = Decimal(0)
            self.complete(str(key), action, NOW - DAY)
        self.complete("1", "Markdown", NOW)
        self.line("low")
        self.line("other", category="D")
        self.line("future", NOW + DAY)
        self.complete("low", "Dump", NOW + timedelta(hours=1))
        self.assertEqual(refresh_leadership(self.db, NOW).saved, 2)
        row = self.db.get(LeadershipSnapshot, (NOW.date(), "R", "C"))
        self.assertEqual((row.low_inventory_value, row.high_inventory_value), (50, 0))
        self.assertEqual((row.value_recovered, row.value_lost), (175, 225))
        self.assertEqual((row.markdown_recovered, row.markdown_lost, row.donate_lost,
                          row.dump_lost, row.vendor_return_recovered), (75, 25, 100, 100, 100))

    def test_carry_forward_and_year_reset(self) -> None:
        self.line("a")
        self.complete("a", "Dump")
        refresh_leadership(self.db, NOW)
        later = NOW + 8*DAY
        self.line("b", later - DAY)
        self.complete("b", "Donate", later - DAY)
        for _ in range(2):
            refresh_leadership(self.db, later)
        row = self.db.get(LeadershipSnapshot, (later.date(), "R", "C"))
        self.assertEqual(row.value_lost, 200)
        self.assertEqual(row.low_inventory_value + row.medium_inventory_value + row.high_inventory_value, 100)
        self.assertEqual(self.db.get(LeadershipSnapshot, (NOW.date(), "R", "C")).value_lost, 100)
        january = NOW.replace(year=2027, month=1, day=1)
        refresh_leadership(self.db, january)
        self.assertEqual(self.db.get(LeadershipSnapshot, (january.date(), "R", "C")).value_lost, 0)

    def test_final_version_original_completion_date_and_rounding(self) -> None:
        po = self.line("a", NOW - 2*DAY)
        po.stop_sell_date = (NOW - DAY).date()
        po.qty_received = 8
        self.complete("a", "Dump", NOW - DAY)
        self.complete("a", "Vendor Return", NOW, qty=1)
        refresh_vendors(self.db, NOW)
        refresh_leadership(self.db, NOW)
        vendor = self.db.scalar(select(VendorPerformance))
        self.assertEqual((vendor.vendor_return_pct, vendor.dump_pct, vendor.performance_score), (13, 0, 97))
        report = self.db.scalar(select(LeadershipSnapshot))
        self.assertEqual((report.value_recovered, report.value_lost), (100, 0))

    def test_prior_month_receipt_and_no_new_activity(self) -> None:
        self.line("old", NOW - 11*DAY)
        self.line("new")
        self.complete("old", "Donate")
        self.complete("new", "Markdown", qty=0)
        refresh_vendors(self.db, NOW)
        refresh_vendors(self.db, NOW + DAY)
        for row in self.db.scalars(select(VendorPerformance)):
            self.assertEqual((row.total_po, row.donate_pct), (1, 80))
        self.assertEqual(refresh_vendors(self.db, NOW.replace(year=2027, month=1)).saved, 0)

    def test_overlap_stops_before_reporting(self) -> None:
        from scripts import refresh_reporting

        with patch.object(refresh_reporting, "ict_engine") as engine, \
             patch.object(refresh_reporting, "run_reports") as run, \
             patch.object(refresh_reporting, "dispose_engines"), patch("builtins.print"):
            engine.begin.return_value.__enter__.return_value.scalar.return_value = False
            self.assertEqual(refresh_reporting.main(), 1)
            run.assert_not_called()

    def test_invalid_history_and_final_daily_run(self) -> None:
        po = self.line("a")
        self.complete("a", "Vendor Return")
        po.vendor_return_allowed = False
        with self.assertRaises(ReportingError):
            refresh_leadership(self.db, NOW)
        po.vendor_return_allowed = True
        refresh_leadership(self.db, NOW)
        self.complete("late", "Donate", NOW + timedelta(minutes=1)).rsc_number_article_id__po_id = "a"
        refresh_leadership(self.db, NOW + timedelta(hours=1))
        refresh_leadership(self.db, NOW + DAY)
        row = self.db.get(LeadershipSnapshot, ((NOW + DAY).date(), "R", "C"))
        self.assertEqual((row.value_recovered, row.value_lost), (100, 100))

    def test_independent_rollback(self) -> None:
        self.line("a")
        self.complete("a", "Dump")
        self.db.commit()

        def fail(session: Session, cutoff: datetime) -> None:
            refresh_vendors(session, cutoff)
            raise ReportingError("forced failure")

        factory = sessionmaker(self.engine)
        event.listen(factory, "loaded_as_persistent", self.restore_zone)
        with patch("scripts.refresh_reporting.ict_session_factory", factory), \
             patch("scripts.refresh_reporting.refresh_vendors", fail), patch("builtins.print"):
            self.assertEqual(run_reports(NOW), 1)
        self.assertIsNone(self.db.scalar(select(VendorPerformance)))
        self.assertIsNotNone(self.db.scalar(select(LeadershipSnapshot)))
