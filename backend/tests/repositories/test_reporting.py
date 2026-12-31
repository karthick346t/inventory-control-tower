from datetime import date

import pytest

from app.models import VendorPerformance
from app.repositories.reporting import previous_snapshots
from tests.fixtures.reporting import ReportingFixture


def test_baseline_is_independent_per_location(reporting: ReportingFixture) -> None:
    today = date(2026, 12, 10)
    for rsc, day in (("A", 1), ("A", 9), ("A", 10), ("B", 3)):
        reporting.db.add(
            VendorPerformance(vendor_id="V", rsc_number=rsc, date=today.replace(day=day))
        )
    rows = previous_snapshots(reporting.db, VendorPerformance, today)
    assert sorted(((row.rsc_number, row.date.day) for row in rows)) == [("A", 9), ("B", 3)]
