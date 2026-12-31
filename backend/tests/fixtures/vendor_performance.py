from contextlib import ExitStack
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.features.vendor_performance import list_vendors
from app.models import ICTUser, RoleScreen, UserRSC, Vendor, VendorPerformance
from app.schemas.vendor_performance import VendorFilters, VendorPage


class VendorFixture:
    def __init__(self, cleanup: ExitStack) -> None:
        engine = create_engine("sqlite://")
        cleanup.callback(engine.dispose)
        self.session = Session(engine)
        self.session.info["subject"] = "buyer"
        cleanup.callback(self.session.close)
        connection = self.session.connection()
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
        for model in (ICTUser, RoleScreen, UserRSC, Vendor, VendorPerformance):
            table = model.__table__
            columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
            connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")

        self.session.add_all(
            [
                RoleScreen(role_id=100, screen_no="2", role_name="Buyer"),
                ICTUser(user_id="buyer", role_id=100, category_id="fruit"),
                UserRSC(user_id="buyer", rsc_number="A"),
                UserRSC(user_id="buyer", rsc_number="B"),
                Vendor(vendor_id="V1", vendor_name="Orchard"),
            ]
        )
        for rsc, day, count, score in (
            ("A", 1, 10, 80),
            ("A", 2, 12, 90),
            ("B", 2, 3, 70),
            ("C", 2, 30, 100),
        ):
            self.session.add(
                VendorPerformance(
                    vendor_id="V1",
                    rsc_number=rsc,
                    date=date(2026, 11, day),
                    total_po=count,
                    performance_score=score,
                    on_time_delivery_pct=score,
                    dump_pct=5,
                    donate_pct=8,
                    vendor_return_pct=9,
                )
            )

    def query(self, **params: object) -> VendorPage:
        return list_vendors(self.session, VendorFilters(**params), date(2026, 12, 21))
