import pytest
from sqlalchemy import CheckConstraint

from app.models import VendorPerformance


def test_stored_reporting_percentage_bounds() -> None:
    checks = {
        str(key.sqltext)
        for key in VendorPerformance.__table__.constraints
        if isinstance(key, CheckConstraint)
    }
    for field in (
        "donate_pct",
        "dump_pct",
        "on_time_delivery_pct",
        "vendor_return_pct",
        "performance_score",
    ):
        assert f"(({field} >= 0) AND ({field} <= 100))" in checks
