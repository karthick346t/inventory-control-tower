from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker

from app.features.reporting import ReportingError, refresh_leadership, refresh_vendors
from app.models import LeadershipSnapshot, VendorPerformance
from app.rules.vendor_performance import monthly_performance
from scripts.refresh_reporting import run_reports
from tests.fixtures.reporting import DAY, NOW, ReportingFixture


def test_vendor_weighting_missed_days_and_rerun(reporting: ReportingFixture) -> None:
    reporting.line("a")
    reporting.complete("a", "Dump")
    assert refresh_vendors(reporting.db, NOW).saved == 1
    later = NOW + 5 * DAY
    for key in ("b", "c", "d"):
        po = reporting.line(key, later - DAY, category="D")
        po.po_scheduled_date -= 4 * DAY
        reporting.complete(key, "Markdown", later - DAY)
    reporting.line("future", later + DAY)
    reporting.complete("future", "Dump", later + DAY)
    reporting.line("other", later, rsc="S")
    reporting.complete("other", "Vendor Return", later)
    for _ in range(2):
        assert refresh_vendors(reporting.db, later).saved == 2
    rows = list(
        reporting.db.scalars(
            select(VendorPerformance).order_by(VendorPerformance.date, VendorPerformance.rsc_number)
        )
    )
    assert len(rows) == 3
    assert rows[0].dump_pct == 80
    assert (rows[1].total_po, rows[1].on_time_delivery_pct, rows[1].dump_pct) == (4, 85, 20)
    assert rows[2].vendor_return_pct == 80


def test_missing_means_invalid_denominator_and_no_new_receipts(reporting: ReportingFixture) -> None:
    po = reporting.line("a")
    event = reporting.complete("a", "Donate", qty=0)
    assert monthly_performance([po], [event], NOW.date())["V", "R"].completed_tasks == 0
    assert refresh_vendors(reporting.db, NOW).issues["missing_mean"] == 1
    event.qty = 8
    po.qty_received = 0
    assert refresh_vendors(reporting.db, NOW).issues["invalid_input"] == 1
    po.qty_received = 10
    assert refresh_vendors(reporting.db, NOW).saved == 1
    prior = reporting.db.scalar(select(VendorPerformance))
    prior.total_po = 15
    prior.on_time_delivery_pct = 71
    assert refresh_vendors(reporting.db, NOW + DAY).saved == 1
    assert reporting.db.get(VendorPerformance, ("V", NOW.date(), "R")).total_po == 15
    current = reporting.db.get(VendorPerformance, ("V", (NOW + DAY).date(), "R"))
    assert (current.total_po, current.on_time_delivery_pct) == (15, 71)


def test_delivery_baseline_and_monthly_task_cohort(reporting: ReportingFixture) -> None:
    reporting.line("a")
    reporting.complete("a", "Dump")
    refresh_vendors(reporting.db, NOW)
    prior = reporting.db.scalar(select(VendorPerformance))
    prior.total_po, prior.on_time_delivery_pct, prior.dump_pct = 3, 90, 1
    later = NOW + 5 * DAY
    reporting.line("b", later - DAY).qty = 0
    reporting.complete("b", "Markdown", later)
    for _ in range(2):
        refresh_vendors(reporting.db, later)
    row = reporting.db.get(VendorPerformance, ("V", later.date(), "R"))
    # (3 * 90 + 100) / 4 = 92.5. Score uses 92.5 before storage rounding.
    assert (row.total_po, row.on_time_delivery_pct, row.dump_pct, row.performance_score) == (
        4,
        93,
        40,
        88,
    )
    assert (prior.total_po, prior.on_time_delivery_pct) == (3, 90)
    january = NOW.replace(year=2027, month=1, day=1)
    reporting.line("c", january)
    reporting.complete("c", "Donate", january)
    refresh_vendors(reporting.db, january)
    reset = reporting.db.get(VendorPerformance, ("V", january.date(), "R"))
    assert (reset.total_po, reset.on_time_delivery_pct, reset.dump_pct, reset.donate_pct) == (
        1,
        100,
        0,
        80,
    )


def test_inventory_and_completion_grain(reporting: ReportingFixture) -> None:
    for key, action in enumerate(("Vendor Return", "Markdown", "Donate", "Dump")):
        po = reporting.line(str(key), NOW - 2 * DAY)
        po.qty = 0
        po.inventory_cost = Decimal(0)
        reporting.complete(str(key), action, NOW - DAY)
    reporting.complete("1", "Markdown", NOW)
    reporting.line("low")
    reporting.line("other", category="D")
    reporting.line("future", NOW + DAY)
    reporting.complete("low", "Dump", NOW + timedelta(hours=1))
    assert refresh_leadership(reporting.db, NOW).saved == 2
    row = reporting.db.get(LeadershipSnapshot, (NOW.date(), "R", "C"))
    assert (row.low_inventory_value, row.high_inventory_value) == (50, 0)
    assert (row.value_recovered, row.value_lost) == (175, 225)
    assert (
        row.markdown_recovered,
        row.markdown_lost,
        row.donate_lost,
        row.dump_lost,
        row.vendor_return_recovered,
    ) == (75, 25, 100, 100, 100)


def test_carry_forward_and_year_reset(reporting: ReportingFixture) -> None:
    reporting.line("a")
    reporting.complete("a", "Dump")
    refresh_leadership(reporting.db, NOW)
    later = NOW + 8 * DAY
    reporting.line("b", later - DAY)
    reporting.complete("b", "Donate", later - DAY)
    for _ in range(2):
        refresh_leadership(reporting.db, later)
    row = reporting.db.get(LeadershipSnapshot, (later.date(), "R", "C"))
    assert row.value_lost == 200
    assert row.low_inventory_value + row.medium_inventory_value + row.high_inventory_value == 100
    assert reporting.db.get(LeadershipSnapshot, (NOW.date(), "R", "C")).value_lost == 100
    january = NOW.replace(year=2027, month=1, day=1)
    refresh_leadership(reporting.db, january)
    assert reporting.db.get(LeadershipSnapshot, (january.date(), "R", "C")).value_lost == 0


def test_final_version_original_completion_date_and_rounding(reporting: ReportingFixture) -> None:
    po = reporting.line("a", NOW - 2 * DAY)
    po.stop_sell_date = (NOW - DAY).date()
    po.qty_received = 8
    reporting.complete("a", "Dump", NOW - DAY)
    reporting.complete("a", "Vendor Return", NOW, qty=1)
    refresh_vendors(reporting.db, NOW)
    refresh_leadership(reporting.db, NOW)
    vendor = reporting.db.scalar(select(VendorPerformance))
    assert (vendor.vendor_return_pct, vendor.dump_pct, vendor.performance_score) == (13, 0, 97)
    report = reporting.db.scalar(select(LeadershipSnapshot))
    assert (report.value_recovered, report.value_lost) == (100, 0)


def test_prior_month_receipt_and_no_new_activity(reporting: ReportingFixture) -> None:
    reporting.line("old", NOW - 11 * DAY)
    reporting.line("new")
    reporting.complete("old", "Donate")
    reporting.complete("new", "Markdown", qty=0)
    refresh_vendors(reporting.db, NOW)
    refresh_vendors(reporting.db, NOW + DAY)
    for row in reporting.db.scalars(select(VendorPerformance)):
        assert (row.total_po, row.donate_pct) == (1, 80)
    assert refresh_vendors(reporting.db, NOW.replace(year=2027, month=1)).saved == 0


def test_overlap_stops_before_reporting() -> None:
    from scripts import refresh_reporting

    with (
        patch.object(refresh_reporting, "ict_engine") as engine,
        patch.object(refresh_reporting, "run_reports") as run,
        patch.object(refresh_reporting, "dispose_engines"),
        patch("builtins.print"),
    ):
        engine.begin.return_value.__enter__.return_value.scalar.return_value = False
        assert refresh_reporting.main() == 1
        run.assert_not_called()


def test_invalid_history_and_final_daily_run(reporting: ReportingFixture) -> None:
    po = reporting.line("a")
    reporting.complete("a", "Vendor Return")
    po.vendor_return_allowed = False
    with pytest.raises(ReportingError):
        refresh_leadership(reporting.db, NOW)
    po.vendor_return_allowed = True
    refresh_leadership(reporting.db, NOW)
    reporting.complete(
        "late", "Donate", NOW + timedelta(minutes=1)
    ).rsc_number_article_id__po_id = "a"
    refresh_leadership(reporting.db, NOW + timedelta(hours=1))
    refresh_leadership(reporting.db, NOW + DAY)
    row = reporting.db.get(LeadershipSnapshot, ((NOW + DAY).date(), "R", "C"))
    assert (row.value_recovered, row.value_lost) == (100, 100)


def test_independent_rollback(reporting: ReportingFixture) -> None:
    reporting.line("a")
    reporting.complete("a", "Dump")
    reporting.db.commit()

    def fail(session: Session, cutoff: datetime) -> None:
        refresh_vendors(session, cutoff)
        raise ReportingError("forced failure")

    factory = sessionmaker(reporting.engine)
    event.listen(factory, "loaded_as_persistent", reporting.restore_zone)
    with (
        patch("scripts.refresh_reporting.ict_session_factory", factory),
        patch("scripts.refresh_reporting.refresh_vendors", fail),
        patch("builtins.print"),
    ):
        assert run_reports(NOW) == 1
    assert reporting.db.scalar(select(VendorPerformance)) is None
    assert reporting.db.scalar(select(LeadershipSnapshot)) is not None
