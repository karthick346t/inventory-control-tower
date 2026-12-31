from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.rules.vendor_performance import monthly_performance
from tests.fixtures.inventory_rules import DAY, NOW, TODAY, receipt, task


def test_received_lines_and_all_completed_tasks_have_separate_denominators() -> None:
    lines = [
        receipt("line"),
        receipt("second", TODAY - DAY),
        receipt("future", TODAY + DAY),
        receipt("third", rsc="B"),
        receipt("other", vendor="Other"),
    ]
    lines[0].po_scheduled_date = TODAY - 2 * DAY
    events = [
        task(str(i), action, "Completed")
        for i, action in enumerate(["Markdown", "Vendor Return", "Donate", "Dump"])
    ]
    events[1].qty = 2
    events[2].qty = 4
    events[3].qty = 8
    events.append(task("older", "Dump", "Completed"))
    events[-1].updated_at = NOW - 15 * DAY
    events.append(task("tomorrow", "Dump", "Completed"))
    events[-1].updated_at = datetime(2026, 12, 10, 20, tzinfo=UTC)
    results = monthly_performance(lines, [*events, task("open")], TODAY)
    assert len(results) == 3
    vendor = results["V", "A"]
    assert (vendor.received_lines, vendor.completed_tasks) == (2, 4)
    assert vendor.on_time_pct == 95
    assert (vendor.vendor_return_pct, vendor.donate_pct, vendor.dump_pct) == (Decimal("2.5"), 5, 10)
    assert vendor.score == Decimal("94.375")
    assert results["V", "B"].score is None


def test_earlier_receipt_and_duplicate_completion() -> None:
    lines = [receipt("line", TODAY - 15 * DAY)]
    event = task(status="Completed")
    metrics = monthly_performance(lines, [event], TODAY)["V", "A"]
    assert metrics.received_lines == 0
    assert metrics.dump_pct == 0
    assert metrics.on_time_pct is None
    with pytest.raises(ValueError):
        monthly_performance(lines, [event, event], TODAY)
