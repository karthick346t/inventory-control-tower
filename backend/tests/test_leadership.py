import unittest
from datetime import date
from decimal import Decimal
from itertools import product
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.rules.leadership import default_period, recovery_band
from app.features.access import AccessDenied
from app.features.leadership import insights, options, rsc_performance
from app.models import (
    Category, ICTUser, RoleScreen, LeadershipSnapshot, ReallocationRequest, UserCategory, UserRSC,
)
from app.schemas.leadership import LeadershipFilters, RankingFilters


class LeadershipTests(unittest.TestCase):
    today = date(2026, 2, 20)

    def setUp(self) -> None:
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "lead"
        self.addCleanup(self.session.close)
        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (Category, ICTUser, RoleScreen, UserCategory, UserRSC, LeadershipSnapshot, ReallocationRequest):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        self.session.add_all([
            ICTUser(user_id="lead", role_id=103),
            RoleScreen(role_id=103, screen_no="5", role_name="Leadership"),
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

    def test_default_period_and_manual_override(self) -> None:
        result = options(self.session, self.today)
        self.assertEqual((result.default_year, result.default_month), (2026, 1))
        self.assertEqual(insights(self.session, LeadershipFilters(year=2025, month=2), self.today).totals.recovered, 900)
        january = date(2026, 1, 1)
        self.assertEqual(default_period(january, {2025: [12], 2026: [1]}), (2025, 12))
        self.assertEqual(default_period(january, {2024: [12], 2025: [3, 11]}), (2025, 11))
        self.assertEqual(default_period(january, {}), (None, None))
        with patch.object(inventory_rules.reporting_defaults, "leadership_period", "latest_available"):
            self.assertEqual(options(self.session, self.today).default_month, 2)

    def test_unrounded_recovery_bands(self) -> None:
        for rate, band in [("0", "low"), ("59.99", "low"), ("60", "medium"),
                           ("79.99", "medium"), ("80", "high"), ("100", "high")]:
            self.assertEqual(recovery_band(Decimal(rate)), band)
        self.add("E", "X", "2026-02-01", 80, 20)
        with patch.object(inventory_rules.reporting_defaults, "recovery_high_pct", 81):
            report = rsc_performance(self.session, RankingFilters(month=2, rscs=["E"]), self.today)
            self.assertEqual((report.recovery_medium_pct, report.recovery_high_pct), (60, 81))
            self.assertEqual(report.records[0].recovery_band, "medium")
            self.assertEqual(report.records[0].recovery_pct, 80)

    def test_network_options_preserve_unmapped_rsc_and_exclude_future_data(self) -> None:
        self.session.add(Category(category_id="X", category_name="Fresh"))
        self.session.add(Category(category_id="future", category_name="Later"))
        self.add("E", "future", "2026-03-01", 5, 1)
        result = options(self.session, self.today)
        self.assertEqual(result.periods, {2025: [2], 2026: [1, 2]})
        self.assertEqual(result.categories, {"Fresh": "X"})
        self.assertEqual(result.regions, {"East": ["A", "C"], "West": ["B"]})
        self.assertEqual(result.rscs, ["A", "B", "C", "D"])
        self.session.info["subject"] = "unknown"
        with self.assertRaises(AccessDenied):
            options(self.session, self.today)

    def test_current_allocation_ignores_temporary_access(self) -> None:
        self.session.add_all([
            RoleScreen(role_id=100, screen_no="1", role_name="Buyer"),
            RoleScreen(role_id=101, screen_no="2", role_name="QC Officer"),
            RoleScreen(role_id=102, screen_no="2", role_name="IC Officer"),
            ICTUser(user_id="owner", user_name="Permanent", role_id=100, category_id="X"),
            ICTUser(user_id="cover", user_name="Temporary", role_id=100, category_id="Y"),
            ICTUser(user_id="qc", user_name="Quality", role_id=101),
            ICTUser(user_id="ic", user_name="Inventory", role_id=102),
            UserCategory(user_id="cover", category_id="X", is_active=True),
            UserCategory(user_id="qc", category_id="X", is_active=True),
            UserCategory(user_id="ic", category_id="Y", is_active=True),
            UserCategory(user_id="ic", category_id="X", is_active=False),
            ReallocationRequest(request_id="leave", category_id="X", requester_user_id="cover",
                                responsible_user_id="owner", action_status="Approved",
                                from_date=self.today, till_date=self.today),
        ])
        for user in ("owner", "cover", "qc", "ic"):
            self.session.add(UserRSC(user_id=user, rsc_number="A", region="East"))

        for category, expected in [
            ("X", ("Permanent", "QC Officer", "Quality")),
            ("Y", ("Temporary", "IC Officer", "Inventory")),
        ]:
            filters = RankingFilters(year=2026, month=2, categories=[category],
                                     rscs=["A", "B"], regions=["East"])
            row, = rsc_performance(self.session, filters, self.today).records
            allocation = row.allocation
            self.assertEqual((allocation.buyer, allocation.officer_role, allocation.officer), expected)

        missing = RankingFilters(categories=["X"], rscs=["B"])
        row, = rsc_performance(self.session, missing, self.today).records
        self.assertIsNone(row.allocation.buyer)
        self.assertIsNone(row.allocation.officer)
        self.assertEqual(row.allocation.officer_role, "QC Officer")
        for categories in ([], ["X", "Y"]):
            filters = RankingFilters(categories=categories, rscs=["A"])
            row, = rsc_performance(self.session, filters, self.today).records
            self.assertIsNone(row.allocation)

    def test_shrink_boundaries_and_zero_denominator(self) -> None:
        cases = [(0, "low"), (2000, "low"), (2001, "medium"), (4000, "medium"),
                 (4001, "high"), (10000, "high")]
        for index, (loss, _) in enumerate(cases):
            self.add(str(index), "S", "2026-02-10", 10000 - loss, loss)
        self.add("zero", "S", "2026-02-10", 0, 0)
        filters = RankingFilters(categories=["S"])
        report = rsc_performance(self.session, filters, self.today)
        self.assertEqual((report.shrink_low_max_pct, report.shrink_medium_max_pct), (20, 40))
        self.assertEqual([(r.shrink_pct, r.shrink_band) for r in report.records],
                         [(Decimal(loss) / 100, band) for loss, band in cases])
        with patch.object(inventory_rules.reporting_defaults, "recovery_high_pct", 81):
            report = rsc_performance(self.session, filters, self.today)
            self.assertEqual(report.shrink_low_max_pct, 19)
            self.assertEqual(report.records[1].shrink_band, "medium")

    def test_shrink_and_recovery_share_filtered_ranking(self) -> None:
        for year, month, regions, rscs, categories, ranking in product(
            (None, 2026), (None, 2), ([], ["East"]), ([], ["A", "B", "C"]),
            ([], ["X", "Y"]), ("top", "bottom"),
        ):
            filters = RankingFilters(year=year, month=month, regions=regions, rscs=rscs,
                                     categories=categories, ranking=ranking)
            rows = rsc_performance(self.session, filters, self.today).records
            self.assertTrue(rows)
            rates = [row.shrink_pct for row in rows]
            self.assertEqual(rates, sorted(rates, reverse=ranking == "bottom"))
            for row in rows:
                self.assertEqual(row.shrink_pct, row.lost * 100 / (row.recovered + row.lost))
                self.assertEqual(row.recovery_pct + row.shrink_pct, 100)
                if month and categories and row.rsc_number == "A":
                    self.assertEqual(row.shrink_pct, 91)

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

    def test_wrong_role_and_missing_identity_denied(self) -> None:
        self.session.info.pop("subject")
        with self.assertRaises(AccessDenied):
            insights(self.session, LeadershipFilters(), self.today)
        self.session.info["subject"] = "lead"
        self.session.get(ICTUser, "lead").role_id = 100
        with self.assertRaises(AccessDenied):
            rsc_performance(self.session, RankingFilters(), self.today)
