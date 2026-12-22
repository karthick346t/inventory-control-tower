import unittest
from datetime import date
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.features.completed_tasks import AccessDenied
from app.features.leadership import insights, options, rsc_performance
from app.models import (
    Category, ICTUser, LeadershipSnapshot, UserRSC,
)
from app.schemas.leadership import LeadershipFilters, RankingFilters


class LeadershipTests(unittest.TestCase):
    today = date(2026, 2, 20)

    def setUp(self) -> None:
        identity = patch.multiple(settings, app_env="local", dev_user_id="lead")
        identity.start()
        self.addCleanup(identity.stop)
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (Category, ICTUser, UserRSC, LeadershipSnapshot):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        self.session.add_all([
            ICTUser(user_id="lead", role_id=103),
            UserRSC(user_id="other", rsc_number="A", region="East"),
            UserRSC(user_id="other", rsc_number="B", region="West"),
            UserRSC(user_id="other", rsc_number="C", region="East"),
        ])
        self.add("A", "X", "2025-02-01", 900, 0)
        self.add("A", "X", "2026-01-31", 1, 0)
        self.add("A", "X", "2026-02-01", 2, 0)
        self.add("A", "X", "2026-02-15", 9, 1)
        self.add("A", "X", "2026-02-21", 999, 0)
        self.add("A", "Y", "2026-02-12", 0, 90)
        self.add("A", "Z", "2026-02-12", 500, 0)
        self.add("B", "X", "2026-02-01", 2, 8)
        self.add("C", "X", "2026-02-01", 0, 0)
        self.add("D", "X", "2026-02-01", 500, 0)

    def add(self, rsc: str, category: str, day: str, recovered: int, lost: int) -> None:
        self.session.add(LeadershipSnapshot(
            rsc_number=rsc, category_id=category, report_date=date.fromisoformat(day),
            low_inventory_value=recovered, medium_inventory_value=lost,
            high_inventory_value=recovered + lost, value_recovered=recovered, value_lost=lost,
            markdown_recovered=recovered, markdown_lost=lost, vendor_return_recovered=0,
            donate_lost=0, dump_lost=0,
        ))

    def test_network_options_preserve_unmapped_rsc_and_exclude_future_data(self) -> None:
        self.session.add(Category(category_id="X", category_name="Fresh"))
        self.session.add(Category(category_id="future", category_name="Later"))
        self.add("E", "future", "2026-03-01", 5, 1)
        result = options(self.session, self.today)
        self.assertEqual(result.periods, {2025: [2], 2026: [1, 2]})
        self.assertEqual(result.categories, {"Fresh": "X"})
        self.assertEqual(result.regions, {"East": ["A", "C"], "West": ["B"]})
        self.assertEqual(result.rscs, ["A", "B", "C", "D"])
        settings.dev_user_id = "unknown"
        with self.assertRaises(AccessDenied):
            options(self.session, self.today)

    def test_combined_filters_and_full_year_trend(self) -> None:
        filters = LeadershipFilters(month=2, regions=["East"], categories=["X"], rscs=["A", "D"])
        report = insights(self.session, filters, self.today)
        self.assertEqual([point.recovered for point in report.trend], [1, 9])
        self.assertEqual(report.totals.total_inventory, 20)
        self.assertEqual(report.totals.critical_inventory, 10)
        self.assertEqual(report.totals.at_risk, 11)
        self.assertEqual([item.percentage for item in report.severity], [45, 5, 50])
        self.assertEqual((report.actions[0].recovered, report.actions[0].lost), (9, 1))
        self.assertIsNone(report.actions[1].lost)

    def test_rank_ratio_of_sums_after_scope_and_latest_selection(self) -> None:
        for ranking, expected in (("top", ("B", 20)), ("bottom", ("A", 9))):
            filters = RankingFilters(
                month=2, ranking=ranking, count=1, categories=["X", "Y"], rscs=["A", "B", "C"]
            )
            row, = rsc_performance(self.session, filters, self.today).records
            self.assertEqual((row.rsc_number, row.recovery_pct), expected)
        east = RankingFilters(regions=["East"], categories=["X"], month=2)
        row, = rsc_performance(self.session, east, self.today).records
        self.assertEqual((row.rsc_number, row.recovery_pct), ("A", 90))

    def test_director_without_mappings_sees_all_categories_and_unmapped_rsc(self) -> None:
        report = insights(self.session, LeadershipFilters(month=2), self.today)
        self.assertEqual(report.totals.recovered, 1011)
        records = rsc_performance(self.session, RankingFilters(month=2), self.today).records
        self.assertEqual([row.rsc_number for row in records], ["D", "A", "B"])
        selected = LeadershipFilters(month=2, categories=["Z"], regions=["East"])
        self.assertEqual(insights(self.session, selected, self.today).totals.recovered, 500)

    def test_missing_and_zero_are_distinct(self) -> None:
        for filters in (LeadershipFilters(categories=["missing"]), LeadershipFilters(rscs=["missing"])):
            self.assertIsNone(insights(self.session, filters, self.today).totals)
        zero = insights(self.session, LeadershipFilters(rscs=["C"]), self.today)
        self.assertEqual(zero.totals.total_inventory, 0)
        self.assertTrue(all(item.percentage is None for item in zero.severity))
        with self.assertRaises(ValidationError):
            RankingFilters(count=0)

    def test_wrong_role_and_nonlocal_identity_denied(self) -> None:
        with patch.object(settings, "app_env", "production"), self.assertRaises(AccessDenied):
            insights(self.session, LeadershipFilters(), self.today)
        self.session.get(ICTUser, "lead").role_id = 100
        with self.assertRaises(AccessDenied):
            rsc_performance(self.session, RankingFilters(), self.today)
