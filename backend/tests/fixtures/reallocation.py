from contextlib import ExitStack
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.features import reallocation as service
from app.models import (
    Category,
    ICTUser,
    ReallocationRequest,
    RoleScreen,
    UserCategory,
    UserMaster,
    UserRSC,
)
from app.schemas.reallocation import NewRequest, Review

NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)
TODAY = NOW.date()
DAY = timedelta(days=1)


def isolated_session(*models: type) -> Session:
    session = Session(create_engine("sqlite://"))
    connection = session.connection()
    connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
    for model in models:
        table = model.__table__
        columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
        connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
    return session


class ReallocationFixture:
    def __init__(self, cleanup: ExitStack) -> None:
        self.db = isolated_session(
            Category,
            ICTUser,
            UserCategory,
            UserRSC,
            RoleScreen,
            ReallocationRequest,
        )
        self.db.info["subject"] = "buyer"
        self.platform = isolated_session(UserMaster)
        cleanup.callback(self.db.close)
        cleanup.callback(self.platform.close)
        self.roles = {
            "buyer": "Buyer",
            "qc": "QC Officer",
            "ic": "IC Officer",
            "dir": "Leadership",
            "admin": "Admin",
        }
        for number, (user, role) in enumerate(self.roles.items()):
            self.db.add(
                RoleScreen(
                    role_id=number, role_name=role, screen_no="6" if role == "Admin" else "1"
                )
            )
            self.db.add(
                ICTUser(user_id=user, role_id=number, category_id="Z" if user == "buyer" else None)
            )
            self.platform.add(UserMaster(user_id=user, user_name=role, email=user + "@example.com"))
        self.db.add_all(
            [
                Category(category_id="Z", category_name="Zucchini"),
                Category(category_id="A", category_name="Apples"),
                Category(category_id="B", category_name="Bread"),
                UserCategory(user_id="buyer", category_id="Z", is_active=True),
                UserCategory(user_id="qc", category_id="A", is_active=True),
                ICTUser(user_id="owner", role_id=0, category_id="A"),
                ICTUser(user_id="other", role_id=0, category_id="B"),
                UserCategory(user_id="other", category_id="A", is_active=True),
                UserRSC(user_id="buyer", rsc_number="1", region="East"),
                UserRSC(user_id="owner", rsc_number="1", region="East"),
                UserRSC(user_id="owner", rsc_number="2", region="West"),
                UserRSC(user_id="other", rsc_number="1", region="East"),
            ]
        )
        self.platform.add(UserMaster(user_id="owner", user_name="Allocated"))
        self.db.commit()
        self.platform.commit()
        self.form = NewRequest(
            category_id="A", from_date=TODAY, till_date=TODAY + 2 * DAY, reason="Coverage"
        )

    def submit(self, form: NewRequest | None = None) -> str:
        self.db.info["subject"] = "buyer"
        return service.submit(self.db, self.platform, form or self.form, NOW).request_id

    def decide(self, key: str, decision: str, expected: str = "Pending", now: datetime = NOW):
        self.db.info["subject"] = "admin"
        return service.review(
            self.db, key, Review(expected_status=expected, decision=decision), now
        )
