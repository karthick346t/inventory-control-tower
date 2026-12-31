from contextlib import ExitStack
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.features.completed_tasks import list_tasks
from app.models import (
    Article,
    ICTUser,
    PurchaseOrder,
    ReallocationRequest,
    RoleScreen,
    TaskVersion,
    UserCategory,
    UserRSC,
    Vendor,
)
from app.schemas.completed_tasks import TaskFilters

TODAY = date(2026, 12, 15)
ZONE = ZoneInfo("Asia/Kolkata")


class CompletedTasksFixture:
    def __init__(self, cleanup: ExitStack) -> None:

        # Only the column layout is needed here. PostgreSQL checks use dialect-specific syntax.
        engine = create_engine("sqlite://")
        cleanup.callback(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "buyer"
        cleanup.callback(self.session.close)
        conn = self.session.connection()
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        conn.connection.driver_connection.create_function("timezone", 2, lambda zone, value: value)
        for model in (
            Article,
            ICTUser,
            PurchaseOrder,
            ReallocationRequest,
            RoleScreen,
            TaskVersion,
            UserCategory,
            UserRSC,
            Vendor,
        ):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            conn.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        for number, (user, role) in enumerate(
            (
                ("buyer", "Buyer"),
                ("qc", "QC Officer"),
                ("ic", "IC Officer"),
            )
        ):
            self.session.add_all(
                [
                    ICTUser(user_id=user, user_name=user, role_id=number, category_id="fruit"),
                    RoleScreen(role_id=number, role_name=role, screen_no="3"),
                    UserCategory(user_id=user, category_id="fruit", is_active=True),
                    UserRSC(user_id=user, rsc_number="east"),
                ]
            )
        self.session.add_all(
            [
                Article(article_id="A10", article_description="Apple", category_id="fruit"),
                Article(article_id="B20", article_description="Pear", category_id="fruit"),
                Article(article_id="X", article_description="Other", category_id="other"),
                Vendor(vendor_id="v", vendor_name="Vendor"),
                PurchaseOrder(
                    rsc_number_article_id__po_id="line",
                    vendor_id="v",
                    location="cold",
                    stop_sell_date=TODAY,
                    code_date=TODAY + timedelta(days=3),
                    po_scheduled_date=TODAY,
                    po_date_received=TODAY,
                    vendor_return_allowed=True,
                    qty=0,
                    inventory_cost=Decimal(0),
                ),
            ]
        )

    def version(
        self,
        key: str,
        day: int = 0,
        hour: int = 12,
        status: str = "Completed",
        action: str = "Vendor Return",
        cost: str = "9",
        **changes: object,
    ) -> None:
        when = datetime(2026, 12, 15, hour) + timedelta(days=day)
        values = dict(
            task_id=key,
            updated_at=when,
            status=status,
            due_date=TODAY,
            qty=4,
            action_type=action,
            inventory_cost=Decimal(cost),
            alert_type="High",
            article_id="A10",
            rsc_number="east",
            po_id="po",
            buyer_user_id="other",
            officer_user_id="qc",
            executed_user_id="qc",
            rsc_number_article_id__po_id="line",
        )
        self.session.add(TaskVersion(**(values | changes)))

    def ids(self, **params: object) -> list[str]:
        page = list_tasks(self.session, TaskFilters(**params), TODAY, ZONE)
        return [row.task_id for row in page.records]
