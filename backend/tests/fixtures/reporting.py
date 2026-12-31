from contextlib import ExitStack
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.models import Article, LeadershipSnapshot, PurchaseOrder, TaskVersion, VendorPerformance

ZONE = ZoneInfo(inventory_rules.business_clock.local_timezone)
NOW = datetime(2026, 12, 10, 12, tzinfo=ZONE)
DAY = timedelta(days=1)


class ReportingFixture:
    def __init__(self, cleanup: ExitStack) -> None:
        self.engine = create_engine("sqlite://")
        cleanup.callback(self.engine.dispose)
        self.db = Session(self.engine)
        cleanup.callback(self.db.close)
        connection = self.db.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (Article, PurchaseOrder, TaskVersion, LeadershipSnapshot, VendorPerformance):
            table = model.__table__
            fields = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            keys = ", ".join(col.name for col in table.primary_key)
            connection.exec_driver_sql(
                f"CREATE TABLE {table.fullname} ({fields}, PRIMARY KEY ({keys}))"
            )
        event.listen(self.db, "loaded_as_persistent", self.restore_zone)

    @staticmethod
    def restore_zone(session: Session, row: object) -> None:
        if isinstance(row, TaskVersion):
            row.updated_at = row.updated_at.replace(tzinfo=ZONE)

    def line(
        self, key: str, at: datetime = NOW, category: str = "C", rsc: str = "R"
    ) -> PurchaseOrder:
        self.db.add(Article(article_id=key, category_id=category))
        po = PurchaseOrder(
            rsc_number_article_id__po_id=key,
            article_id=key,
            vendor_id="V",
            rsc_number=rsc,
            po_date_received=at.date(),
            po_scheduled_date=at.date(),
            qty_received=10,
            qty=5,
            inventory_cost=Decimal("50"),
            stop_sell_date=at.date() + 10 * DAY,
            code_date=at.date() + 15 * DAY,
            vendor_return_allowed=True,
        )
        self.db.add(po)
        return po

    def complete(self, key: str, action: str, at: datetime = NOW, qty: int = 8) -> TaskVersion:
        task = TaskVersion(
            task_id=key,
            rsc_number_article_id__po_id=key,
            status="Completed",
            updated_at=at,
            alert_type="High",
            action_type=action,
            action_details=25 if action == "Markdown" else None,
            qty=qty,
            inventory_cost=Decimal("100"),
        )
        self.db.add(task)
        return task
