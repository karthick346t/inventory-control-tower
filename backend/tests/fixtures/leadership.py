from contextlib import ExitStack
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import (
    Category,
    ICTUser,
    LeadershipSnapshot,
    ReallocationRequest,
    RoleScreen,
    UserCategory,
    UserRSC,
)


class LeadershipFixture:
    today = date(2026, 2, 20)

    def __init__(self, cleanup: ExitStack) -> None:
        engine = create_engine("sqlite://")
        cleanup.callback(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "lead"
        cleanup.callback(self.session.close)
        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (
            Category,
            ICTUser,
            RoleScreen,
            UserCategory,
            UserRSC,
            LeadershipSnapshot,
            ReallocationRequest,
        ):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        self.session.add_all(
            [
                ICTUser(user_id="lead", role_id=103),
                RoleScreen(role_id=103, screen_no="5", role_name="Leadership"),
                UserRSC(user_id="other", rsc_number="A", region="East"),
                UserRSC(user_id="other", rsc_number="B", region="West"),
                UserRSC(user_id="other", rsc_number="C", region="East"),
            ]
        )
        self.add("A", "X", "2025-02-01", 900, 0)
        self.add("A", "X", "2026-01-31", 1, 0)
        self.add("A", "X", "2026-02-01", 2, 0)
        self.add("A", "X", "2026-02-15", 9, 1)
        self.add("A", "X", "2026-02-21", 999, 0)
        self.add("A", "Y", "2026-02-12", 0, 90)
        self.add("A", "Z", "2026-02-12", 500, 0)
        self.add("B", "X", "2026-02-01", 2, 8)
        self.add("C", "X", "2026-02-01", 0, 0)
        self.add("D", "X", "2026-02-01", 500, 0)

    def add(self, rsc: str, category: str, day: str, recovered: int, lost: int) -> None:
        self.session.add(
            LeadershipSnapshot(
                rsc_number=rsc,
                category_id=category,
                report_date=date.fromisoformat(day),
                low_inventory_value=recovered,
                medium_inventory_value=lost,
                high_inventory_value=recovered + lost,
                value_recovered=recovered,
                value_lost=lost,
                markdown_recovered=recovered,
                markdown_lost=lost,
                vendor_return_recovered=0,
                donate_lost=0,
                dump_lost=0,
            )
        )
