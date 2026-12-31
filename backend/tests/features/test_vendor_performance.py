from datetime import date

import pytest

from app.features.access import AccessDenied
from app.features.leadership import vendors
from app.models import ICTUser, RoleScreen, Vendor, VendorPerformance
from app.schemas.vendor_performance import VendorFilters
from tests.fixtures.vendor_performance import VendorFixture


def test_director_network_scope_uses_latest_monthly_snapshots(vendor_data: VendorFixture) -> None:
    today = date(2026, 12, 21)
    with pytest.raises(AccessDenied):
        vendors(vendor_data.session, VendorFilters(), today)
    vendor_data.session.add(ICTUser(user_id="director", role_id=103))
    vendor_data.session.add(RoleScreen(role_id=103, screen_no="5", role_name="Leadership"))
    vendor_data.session.info["subject"] = "director"
    with pytest.raises(AccessDenied):
        vendor_data.query()
    network = vendors(vendor_data.session, VendorFilters(), today)
    assert network.rsc_options == ["A", "B", "C"]
    assert network.records[0].total_po == 12 + 3 + 30
    selected = vendors(vendor_data.session, VendorFilters(rscs=["C"]), today)
    assert selected.records[0].total_po == 30
    assert selected.records[0].performance_score == 94.5


def test_fuzzy_identifiers_and_multiword_search(vendor_data: VendorFixture) -> None:
    vendor_data.session.add_all(
        [
            Vendor(vendor_id="VEN012", vendor_name="Northern Harvest Foods"),
            VendorPerformance(
                vendor_id="VEN012",
                rsc_number="A",
                date=date(2026, 11, 1),
                total_po=5,
                performance_score=90,
                on_time_delivery_pct=90,
                dump_pct=5,
                donate_pct=5,
                vendor_return_pct=5,
            ),
        ]
    )
    for search in (
        "ven021",
        "vne012",
        "VN012",
        "northren harvest",
        "nrth",
        "norxth",
        "nortx",
        "notrh",
    ):
        assert vendor_data.query(vendor_search=search).total == 1
    assert vendor_data.query(vendor_search="VEN013").total == 0


def test_scope(vendor_data: VendorFixture) -> None:
    assert vendor_data.query(rscs=["C"]).total == 0
    assert vendor_data.query().rsc_options == ["A", "B"]
    assert vendor_data.query(rscs=["A", "C"]).records[0].total_po == 12


def test_vendor_without_category_or_purchase_order_mapping(vendor_data: VendorFixture) -> None:
    vendor_data.session.add_all(
        [
            Vendor(vendor_id="V2", vendor_name="Other"),
            VendorPerformance(
                vendor_id="V2",
                rsc_number="B",
                date=date(2026, 11, 2),
                total_po=6,
                performance_score=91,
                on_time_delivery_pct=94,
                dump_pct=3,
                donate_pct=5,
                vendor_return_pct=7,
            ),
        ]
    )
    assert {row.vendor_id for row in vendor_data.query().records} == {"V1", "V2"}


def test_access_requires_buyer_with_screen_permission(vendor_data: VendorFixture) -> None:
    vendor_data.session.add_all(
        [
            RoleScreen(role_id=101, screen_no="2", role_name="QC Officer"),
            ICTUser(user_id="officer", role_id=101),
            ICTUser(user_id="no_screen", role_id=102),
        ]
    )
    for user in ("officer", "no_screen", "unknown"):
        vendor_data.session.info["subject"] = user
        with pytest.raises(AccessDenied):
            vendor_data.query()
    vendor_data.session.info.pop("subject")
    with pytest.raises(AccessDenied):
        vendor_data.query()
