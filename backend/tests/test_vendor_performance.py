import unittest
from datetime import date
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.features.completed_tasks import AccessDenied
from app.features.leadership import vendors
from app.features.vendor_performance import list_vendors
from app.models import ICTUser, RoleScreen, UserRSC, Vendor, VendorPerformance
from app.schemas.vendor_performance import VendorFilters, VendorPage


class VendorTests(unittest.TestCase):
    def setUp(self) -> None:
        identity = patch.multiple(settings, app_env="local", dev_user_id="buyer")
        identity.start()
        self.addCleanup(identity.stop)
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (ICTUser, RoleScreen, UserRSC, Vendor, VendorPerformance):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        self.session.add_all([
            RoleScreen(role_id=100, screen_no="2", role_name="Buyer"),
            ICTUser(user_id="buyer", role_id=100, category_id="fruit"),
            UserRSC(user_id="buyer", rsc_number="A"),
            UserRSC(user_id="buyer", rsc_number="B"),
            Vendor(vendor_id="V1", vendor_name="Orchard"),
        ])
        for rsc, day, count, score in (("A", 1, 10, 80), ("A", 2, 12, 90),
                                       ("B", 2, 3, 70), ("C", 2, 30, 100)):
            self.session.add(VendorPerformance(
                vendor_id="V1", rsc_number=rsc, date=date(2026, 11, day),
                total_po=count, performance_score=score, on_time_delivery_pct=score,
                dump_pct=5, donate_pct=8, vendor_return_pct=9,
            ))

    def query(self, **params: object) -> VendorPage:
        return list_vendors(self.session, VendorFilters(**params), date(2026, 12, 21))

    def test_equal_snapshot_weight_and_recalculated_score(self) -> None:
        page = self.query()
        self.assertEqual(page.total, 1)
        row, = page.records
        self.assertEqual(row.total_po, 15)
        self.assertEqual(row.on_time_delivery_pct, 80)
        self.assertEqual(row.performance_score, 89.5)

    def test_only_latest_cumulative_snapshot_per_rsc_contributes(self) -> None:
        self.session.add(VendorPerformance(
            vendor_id="V1", rsc_number="B", date=date(2026, 11, 3),
            total_po=5, performance_score=1, on_time_delivery_pct=85,
            dump_pct=4, donate_pct=10, vendor_return_pct=12,
        ))
        row, = self.query(rscs=["A", "B"]).records
        self.assertEqual(row.total_po, 12 + 5)
        self.assertEqual(row.on_time_delivery_pct, 87.5)
        self.assertEqual((row.dump_pct, row.donate_pct, row.vendor_return_pct), (4.5, 9, 10.5))
        self.assertEqual(row.performance_score, 90.875)

    def test_score_order_across_pages_with_ties(self) -> None:
        for key, delivery in (("V2", 80), ("V3", 95)):
            self.session.add(Vendor(vendor_id=key, vendor_name="Orchard"))
            self.session.add(VendorPerformance(
                vendor_id=key, rsc_number="A", date=date(2026, 11, 1),
                total_po=7, performance_score=1, on_time_delivery_pct=delivery,
                dump_pct=5, donate_pct=8, vendor_return_pct=9,
            ))
        for order, expected in (
            ("asc", ["V1", "V2", "V3"]),
            ("desc", ["V3", "V1", "V2"]),
        ):
            with self.subTest(order=order):
                pages = [self.query(sort_order=order, page=i, page_size=2) for i in (1, 2)]
                self.assertEqual([p.total for p in pages], [3, 3])
                self.assertEqual([r.vendor_id for p in pages for r in p.records], expected)
        self.assertEqual(self.query().records[0].vendor_id, "V3")

    def test_reject_removed_filter_and_invalid_sort(self) -> None:
        for params in ({"scores": [80]}, {"sort_order": "other"}):
            with self.assertRaises(ValidationError):
                VendorFilters(**params)

    def test_filters_before_count_and_pagination(self) -> None:
        page = self.query(vendor_search="CHar", sort_order="asc", rscs=["A", "C"],
                          year=2026, month=11, page_size=1, page=1)
        self.assertEqual((page.total, page.records[0].performance_score), (1, 92))
        self.assertEqual(self.query(vendor_search="v1", rscs=["B"]).total, 1)
        self.assertEqual(self.query(month=10).total, 0)
        self.assertEqual(self.query(year=2025).total, 0)
        self.assertEqual(self.query(vendor_search="%").total, 0)

    def test_director_network_scope_uses_latest_monthly_snapshots(self) -> None:
        today = date(2026, 12, 21)
        with self.assertRaises(AccessDenied):
            vendors(self.session, VendorFilters(), today)
        self.session.add(ICTUser(user_id="director", role_id=103))
        settings.dev_user_id = "director"
        with self.assertRaises(AccessDenied):
            self.query()
        network = vendors(self.session, VendorFilters(), today)
        self.assertEqual(network.rsc_options, ["A", "B", "C"])
        self.assertEqual(network.records[0].total_po, 12 + 3 + 30)
        selected = vendors(self.session, VendorFilters(rscs=["C"]), today)
        self.assertEqual(selected.records[0].total_po, 30)
        self.assertEqual(selected.records[0].performance_score, 94.5)

    def test_fuzzy_identifiers_and_multiword_search(self) -> None:
        self.session.add_all([
            Vendor(vendor_id="VEN012", vendor_name="Northern Harvest Foods"),
            VendorPerformance(
                vendor_id="VEN012", rsc_number="A", date=date(2026, 11, 1),
                total_po=5, performance_score=90, on_time_delivery_pct=90,
                dump_pct=5, donate_pct=5, vendor_return_pct=5,
            ),
        ])
        for search in ("ven021", "vne012", "VN012", "northren harvest"):
            self.assertEqual(self.query(vendor_search=search).total, 1)
        self.assertEqual(self.query(vendor_search="VEN013").total, 0)

    def test_search_and_all_sort_columns_before_paging(self) -> None:
        for key, name, number in (("V2", "Orchard Grove", 2), ("V3", "Orchrad", 3)):
            self.session.add_all([
                Vendor(vendor_id=key, vendor_name=name),
                VendorPerformance(
                    vendor_id=key, rsc_number="B", date=date(2026, 11, 1),
                    total_po=number, performance_score=0, on_time_delivery_pct=80 + number,
                    dump_pct=number, donate_pct=number, vendor_return_pct=number,
                ),
            ])
        for column in ("vendor_id", "vendor_name", "total_po", "on_time_delivery_pct",
                       "dump_pct", "donate_pct", "vendor_return_pct", "performance_score"):
            for direction in ("asc", "desc"):
                rows = [self.query(sort_by=column, sort_order=direction, page=i, page_size=1).records[0]
                        for i in range(1, 4)]
                values = [getattr(row, column) for row in rows]
                self.assertEqual(values, sorted(values, reverse=direction == "desc"))
                self.assertEqual(len({row.vendor_id for row in rows}), 3)
        self.assertEqual([row.vendor_id for row in self.query(vendor_search="ORCHARD").records],
                         ["V1", "V2", "V3"])
        self.assertEqual(self.query(vendor_search="Orchadr", rscs=["C"]).total, 0)
        with self.assertRaises(ValidationError):
            VendorFilters(sort_by="unknown")

    def test_scope(self) -> None:
        self.assertEqual(self.query(rscs=["C"]).total, 0)
        self.assertEqual(self.query().rsc_options, ["A", "B"])
        self.assertEqual(self.query(rscs=["A", "C"]).records[0].total_po, 12)

    def test_vendor_without_category_or_purchase_order_mapping(self) -> None:
        self.session.add_all([
            Vendor(vendor_id="V2", vendor_name="Other"),
            VendorPerformance(
                vendor_id="V2", rsc_number="B", date=date(2026, 11, 2),
                total_po=6, performance_score=91, on_time_delivery_pct=94,
                dump_pct=3, donate_pct=5, vendor_return_pct=7,
            ),
        ])
        self.assertEqual({row.vendor_id for row in self.query().records}, {"V1", "V2"})

    def test_access_requires_local_buyer_with_screen_permission(self) -> None:
        self.session.add_all([
            RoleScreen(role_id=101, screen_no="2", role_name="QC Officer"),
            ICTUser(user_id="officer", role_id=101),
            ICTUser(user_id="no_screen", role_id=102),
        ])
        for user in ("officer", "no_screen", "unknown"):
            settings.dev_user_id = user
            with self.assertRaises(AccessDenied):
                self.query()
        settings.dev_user_id = "buyer"
        settings.app_env = "production"
        with self.assertRaises(AccessDenied):
            self.query()
