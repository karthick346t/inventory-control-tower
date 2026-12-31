from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.models import PurchaseOrder, TaskVersion

TODAY = date(2026, 12, 10)
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def receipt(line: str, received: date = TODAY, rsc: str = "A", vendor: str = "V") -> PurchaseOrder:
    return PurchaseOrder(
        rsc_number_article_id__po_id=line,
        vendor_id=vendor,
        rsc_number=rsc,
        po_scheduled_date=TODAY,
        po_date_received=received,
        qty_received=20,
        qty=10,
        inventory_cost=Decimal("10.01"),
        vendor_return_allowed=True,
        stop_sell_date=TODAY,
        code_date=TODAY + 4 * DAY,
    )


def task(key: str = "T", action: str = "Markdown", status: str = "In Progress") -> TaskVersion:
    return TaskVersion(
        task_id=key,
        officer_user_id="qc",
        status=status,
        action_type=action,
        alert_type="High",
        action_details=25 if action == "Markdown" else None,
        updated_at=NOW,
        qty=10,
        due_date=TODAY,
        rsc_number_article_id__po_id="line",
    )
