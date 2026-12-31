from contextlib import ExitStack
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.features import buyer
from app.models import (
    Article,
    Category,
    ICTUser,
    Notification,
    PurchaseOrder,
    ReallocationRequest,
    RoleScreen,
    TaskVersion,
    UserCategory,
    UserRSC,
    Vendor,
)
from app.schemas.buyer import TaskChange, TaskChanges, WorklistFilters
from app.schemas.officer import OfficerChange

ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 23, 12, tzinfo=ZONE)
TODAY = NOW.date()
DAY = timedelta(days=1)


class BuyerFixture:
    def __init__(self, cleanup: ExitStack) -> None:
        engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        cleanup.callback(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "buyer"
        cleanup.callback(self.session.close)

        # SQLite discards timezone offsets when returning task timestamps.
        @event.listens_for(self.session, "loaded_as_persistent")
        def restore_zone(session: Session, instance: object) -> None:
            if isinstance(instance, TaskVersion):
                instance.updated_at = instance.updated_at.replace(tzinfo=ZONE)

        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        connection.connection.driver_connection.create_function(
            "timezone", 2, lambda zone, value: value
        )
        for model in (
            Article,
            Category,
            ICTUser,
            Notification,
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
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
        self.session.add_all(
            [
                ICTUser(user_id="buyer", role_id=100, category_id="F", user_name="Buyer"),
                ICTUser(user_id="officer", role_id=101, user_name="Officer"),
                RoleScreen(role_id=100, screen_no="1", role_name="Buyer"),
                RoleScreen(role_id=100, screen_no="3", role_name="Buyer"),
                RoleScreen(role_id=101, screen_no="3", role_name="QC Officer"),
                UserRSC(user_id="buyer", rsc_number="A"),
                UserRSC(user_id="buyer", rsc_number="B"),
                UserCategory(user_id="buyer", category_id="F", is_active=True),
                Category(category_id="F", category_name="Fruit"),
                Category(category_id="D", category_name="Dairy"),
                Article(article_id="X", category_id="F", article_description="Apples"),
                Article(article_id="Y", category_id="D", article_description="Milk"),
                Vendor(vendor_id="V", vendor_name="Farm"),
                Vendor(vendor_id="W", vendor_name="Market"),
            ]
        )

    def line(
        self,
        key: str,
        cost: str = "10.25",
        elapsed: int = 9,
        rsc: str = "A",
        vendor: str = "V",
        article: str = "X",
        qty: int = 5,
    ) -> PurchaseOrder:
        received = TODAY - elapsed * DAY
        line = PurchaseOrder(
            rsc_number_article_id__po_id=key,
            rsc_number=rsc,
            po_id=key,
            article_id=article,
            vendor_id=vendor,
            qty=qty,
            inventory_cost=Decimal(cost),
            location="Cold",
            po_date_received=received,
            po_scheduled_date=received,
            stop_sell_date=received + 10 * DAY,
            code_date=received + 15 * DAY,
            vendor_return_allowed=True,
        )
        self.session.add(line)
        return line

    def version(self, key: str, status: str = "Pending", hour: int = 10, due: int = 0) -> None:
        po = self.session.get(PurchaseOrder, key)
        self.session.add(
            TaskVersion(
                task_id="task-" + key,
                rsc_number_article_id__po_id=key,
                updated_at=NOW.replace(hour=hour),
                status=status,
                due_date=TODAY + due * DAY,
                action_type="Markdown",
                action_details=25,
                officer_user_id="officer",
                executed_user_id="buyer" if status == "Assigned" else "officer",
                article_id=po.article_id,
                rsc_number=po.rsc_number,
                alert_type="High",
                po_id=key,
                inventory_cost=po.inventory_cost,
                qty=po.qty,
            )
        )

    def page(self, **filters: object):
        return buyer.worklist(self.session, NOW, WorklistFilters(**filters))

    def prepare_changes(self, *keys: str, status: str = "Pending") -> list[TaskChange]:
        self.session.add_all(
            [
                UserRSC(user_id="officer", rsc_number="A"),
                UserCategory(user_id="officer", category_id="F", is_active=True),
            ]
        )
        for key in keys:
            self.line(key)
            self.version(key, status)
        self.session.commit()
        return [
            TaskChange(
                task_id="task-" + key,
                updated_at=NOW.replace(hour=10),
                status=status,
                officer_id="officer",
                due_date=TODAY,
                action="Markdown",
                markdown_percentage=25,
            )
            for key in keys
        ]

    def save(self, *changes: TaskChange, now: datetime = NOW) -> None:
        buyer.save_changes(self.session, TaskChanges(changes=list(changes)), lambda: now)

    def officer_scope(self, role: str = "QC Officer") -> None:
        self.session.info["subject"] = "officer"
        self.session.get(RoleScreen, (101, "3")).role_name = role
        self.session.add_all(
            [
                RoleScreen(role_id=101, screen_no="4", role_name=role),
                UserRSC(user_id="officer", rsc_number="A"),
                UserCategory(user_id="officer", category_id="F", is_active=True),
            ]
        )

    def execution(
        self,
        key: str,
        status: str = "In Progress",
        action: str = "Markdown",
        elapsed: int = 10,
        rsc: str = "A",
    ) -> OfficerChange:
        self.line(key, "100", elapsed, rsc=rsc).qty_received = 12
        self.version(key, "Assigned", 8, due=-1)
        if status == "In Progress":
            self.version(key, status, 9, due=-1)
        for row in self.session.scalars(
            select(TaskVersion).where(TaskVersion.task_id == "task-" + key)
        ):
            row.action_type = action
            row.action_details = 25 if action == "Markdown" else None
        self.session.commit()
        return OfficerChange(
            task_id="task-" + key,
            updated_at=NOW.replace(hour=8 if status == "Assigned" else 9),
            status=status,
            target="In Progress" if status == "Assigned" else "Completed",
            comment=None if status == "Assigned" else "Done",
        )
