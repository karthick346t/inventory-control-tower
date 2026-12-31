from datetime import date

import pytest
from pydantic import ValidationError

from app.models import Vendor, VendorPerformance
from app.schemas.vendor_performance import VendorFilters
from tests.fixtures.vendor_performance import VendorFixture


def test_equal_snapshot_weight_and_recalculated_score(vendor_data: VendorFixture) -> None:
    page = vendor_data.query()
    assert page.total == 1
    (row,) = page.records
    assert row.total_po == 15
    assert row.on_time_delivery_pct == 80
    assert row.performance_score == 89.5


def test_only_latest_cumulative_snapshot_per_rsc_contributes(vendor_data: VendorFixture) -> None:
    vendor_data.session.add(
        VendorPerformance(
            vendor_id="V1",
            rsc_number="B",
            date=date(2026, 11, 3),
            total_po=5,
            performance_score=1,
            on_time_delivery_pct=85,
            dump_pct=4,
            donate_pct=10,
            vendor_return_pct=12,
        )
    )
    (row,) = vendor_data.query(rscs=["A", "B"]).records
    assert row.total_po == 12 + 5
    assert row.on_time_delivery_pct == 87.5
    assert (row.dump_pct, row.donate_pct, row.vendor_return_pct) == (4.5, 9, 10.5)
    assert row.performance_score == 90.875


@pytest.mark.parametrize(
    "order,expected",
    (
        ("asc", ["V1", "V2", "V3"]),
        ("desc", ["V3", "V1", "V2"]),
    ),
    ids=["ascending", "descending"],
)
def test_score_order_across_pages_with_ties(
    vendor_data: VendorFixture, order: str, expected: list[str]
) -> None:
    for key, delivery in (("V2", 80), ("V3", 95)):
        vendor_data.session.add(Vendor(vendor_id=key, vendor_name="Orchard"))
        vendor_data.session.add(
            VendorPerformance(
                vendor_id=key,
                rsc_number="A",
                date=date(2026, 11, 1),
                total_po=7,
                performance_score=1,
                on_time_delivery_pct=delivery,
                dump_pct=5,
                donate_pct=8,
                vendor_return_pct=9,
            )
        )
    pages = [vendor_data.query(sort_order=order, page=i, page_size=2) for i in (1, 2)]
    assert [p.total for p in pages] == [3, 3]
    assert [r.vendor_id for p in pages for r in p.records] == expected

    assert vendor_data.query().records[0].vendor_id == "V3"


def test_filters_before_count_and_pagination(vendor_data: VendorFixture) -> None:
    page = vendor_data.query(
        vendor_search="CHar",
        sort_order="asc",
        rscs=["A", "C"],
        year=2026,
        month=11,
        page_size=1,
        page=1,
    )
    assert (page.total, page.records[0].performance_score) == (1, 92)
    assert vendor_data.query(vendor_search="v1", rscs=["B"]).total == 1
    assert vendor_data.query(month=10).total == 0
    assert vendor_data.query(year=2025).total == 0
    assert vendor_data.query(vendor_search="%").total == 0


def test_search_and_all_sort_columns_before_paging(vendor_data: VendorFixture) -> None:
    for key, name, number in (("V2", "Orchard Grove", 2), ("V3", "Orchrad", 3)):
        vendor_data.session.add_all(
            [
                Vendor(vendor_id=key, vendor_name=name),
                VendorPerformance(
                    vendor_id=key,
                    rsc_number="B",
                    date=date(2026, 11, 1),
                    total_po=number,
                    performance_score=0,
                    on_time_delivery_pct=80 + number,
                    dump_pct=number,
                    donate_pct=number,
                    vendor_return_pct=number,
                ),
            ]
        )
    for column in (
        "vendor_id",
        "vendor_name",
        "total_po",
        "on_time_delivery_pct",
        "dump_pct",
        "donate_pct",
        "vendor_return_pct",
        "performance_score",
    ):
        for direction in ("asc", "desc"):
            rows = [
                vendor_data.query(
                    sort_by=column, sort_order=direction, page=i, page_size=1
                ).records[0]
                for i in range(1, 4)
            ]
            values = [getattr(row, column) for row in rows]
            assert values == sorted(values, reverse=direction == "desc")
            assert len({row.vendor_id for row in rows}) == 3
    assert [row.vendor_id for row in vendor_data.query(vendor_search="ORCHARD").records] == [
        "V1",
        "V2",
        "V3",
    ]
    assert vendor_data.query(vendor_search="Orchadr", rscs=["C"]).total == 0
    with pytest.raises(ValidationError):
        VendorFilters(sort_by="unknown")
