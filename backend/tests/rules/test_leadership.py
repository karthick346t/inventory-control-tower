from datetime import date
from decimal import Decimal
from itertools import product
from unittest.mock import patch

import pytest

from app.core.inventory_config import inventory_rules
from app.features.leadership import insights, options, rsc_performance
from app.rules.leadership import default_period, recovery_band
from app.schemas.leadership import LeadershipFilters, RankingFilters
from tests.fixtures.leadership import LeadershipFixture


def test_default_period_and_manual_override(leadership_data: LeadershipFixture) -> None:
    result = options(leadership_data.session, leadership_data.today)
    assert (result.default_year, result.default_month) == (2026, 1)
    assert (
        insights(
            leadership_data.session, LeadershipFilters(year=2025, month=2), leadership_data.today
        ).totals.recovered
        == 900
    )
    january = date(2026, 1, 1)
    assert default_period(january, {2025: [12], 2026: [1]}) == (2025, 12)
    assert default_period(january, {2024: [12], 2025: [3, 11]}) == (2025, 11)
    assert default_period(january, {}) == (None, None)
    with patch.object(inventory_rules.reporting_defaults, "leadership_period", "latest_available"):
        assert options(leadership_data.session, leadership_data.today).default_month == 2


def test_unrounded_recovery_bands(leadership_data: LeadershipFixture) -> None:
    for rate, band in [
        ("0", "low"),
        ("59.99", "low"),
        ("60", "medium"),
        ("79.99", "medium"),
        ("80", "high"),
        ("100", "high"),
    ]:
        assert recovery_band(Decimal(rate)) == band
    leadership_data.add("E", "X", "2026-02-01", 80, 20)
    with patch.object(inventory_rules.reporting_defaults, "recovery_high_pct", 81):
        report = rsc_performance(
            leadership_data.session, RankingFilters(month=2, rscs=["E"]), leadership_data.today
        )
        assert (report.recovery_medium_pct, report.recovery_high_pct) == (60, 81)
        assert report.records[0].recovery_band == "medium"
        assert report.records[0].recovery_pct == 80


def test_shrink_boundaries_and_zero_denominator(leadership_data: LeadershipFixture) -> None:
    cases = [
        (0, "low"),
        (2000, "low"),
        (2001, "medium"),
        (4000, "medium"),
        (4001, "high"),
        (10000, "high"),
    ]
    for index, (loss, _) in enumerate(cases):
        leadership_data.add(str(index), "S", "2026-02-10", 10000 - loss, loss)
    leadership_data.add("zero", "S", "2026-02-10", 0, 0)
    filters = RankingFilters(categories=["S"])
    report = rsc_performance(leadership_data.session, filters, leadership_data.today)
    assert (report.shrink_low_max_pct, report.shrink_medium_max_pct) == (20, 40)
    assert [(r.shrink_pct, r.shrink_band) for r in report.records] == [
        (Decimal(loss) / 100, band) for loss, band in cases
    ]
    with patch.object(inventory_rules.reporting_defaults, "recovery_high_pct", 81):
        report = rsc_performance(leadership_data.session, filters, leadership_data.today)
        assert report.shrink_low_max_pct == 19
        assert report.records[1].shrink_band == "medium"


def test_shrink_and_recovery_share_filtered_ranking(leadership_data: LeadershipFixture) -> None:
    for year, month, regions, rscs, categories, ranking in product(
        (None, 2026),
        (None, 2),
        ([], ["East"]),
        ([], ["A", "B", "C"]),
        ([], ["X", "Y"]),
        ("top", "bottom"),
    ):
        filters = RankingFilters(
            year=year,
            month=month,
            regions=regions,
            rscs=rscs,
            categories=categories,
            ranking=ranking,
        )
        rows = rsc_performance(leadership_data.session, filters, leadership_data.today).records
        assert rows
        rates = [row.shrink_pct for row in rows]
        assert rates == sorted(rates, reverse=ranking == "bottom")
        for row in rows:
            assert row.shrink_pct == row.lost * 100 / (row.recovered + row.lost)
            assert row.recovery_pct + row.shrink_pct == 100
            if month and categories and row.rsc_number == "A":
                assert row.shrink_pct == 91


def test_rank_ratio_of_sums_after_scope_and_latest_selection(
    leadership_data: LeadershipFixture,
) -> None:
    for ranking, expected in (("top", ("B", 20)), ("bottom", ("A", 9))):
        filters = RankingFilters(
            month=2, ranking=ranking, count=1, categories=["X", "Y"], rscs=["A", "B", "C"]
        )
        (row,) = rsc_performance(leadership_data.session, filters, leadership_data.today).records
        assert (row.rsc_number, row.recovery_pct) == expected
    east = RankingFilters(regions=["East"], categories=["X"], month=2)
    (row,) = rsc_performance(leadership_data.session, east, leadership_data.today).records
    assert (row.rsc_number, row.recovery_pct) == ("A", 90)
