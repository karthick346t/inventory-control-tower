from contextlib import ExitStack
from secrets import token_urlsafe
from unittest.mock import patch

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import auth
from app.core.config import settings
from app.core.security import LoginLimiter
from app.db.session import get_ict_session, get_platform_session
from app.main import app
from app.models import (
    Category,
    ICTUser,
    Notification,
    ReallocationRequest,
    RoleScreen,
    UserCategory,
    UserMaster,
    UserRSC,
)

API = settings.api_prefix
AUTH = API + "/auth"


class AuthenticationFixture:
    def __init__(self, cleanup: ExitStack) -> None:
        cleanup.enter_context(
            patch.multiple(
                settings,
                app_env="local",
                cookie_secure=False,
                jwt_secret=SecretStr(token_urlsafe(48)),
                access_minutes=30,
                session_hours=8,
                login_attempts=10,
            )
        )
        cleanup.enter_context(patch.object(auth, "limiter", LoginLimiter()))
        self.engine = create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        cleanup.callback(self.engine.dispose)
        self.form = {"email": "Buyer@example.test", "password": token_urlsafe(16)}
        with Session(self.engine) as db, db.begin():
            connection = db.connection()
            connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
            for model in (
                Category,
                ICTUser,
                Notification,
                ReallocationRequest,
                RoleScreen,
                UserCategory,
                UserMaster,
                UserRSC,
            ):
                table = model.__table__
                columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
                connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
            db.add_all(
                [
                    UserMaster(
                        user_id="b",
                        user_name="Test",
                        email=self.form["email"].lower(),
                        password_hash=PasswordHasher().hash(self.form["password"]),
                    ),
                    ICTUser(user_id="b", role_id=100, category_id="c"),
                    RoleScreen(role_id=100, role_name="Buyer", screen_no="1"),
                    RoleScreen(role_id=100, role_name="Buyer", screen_no="3"),
                    RoleScreen(role_id=104, role_name="Admin", screen_no="6"),
                    Category(category_id="c", category_name="Test"),
                    UserCategory(user_id="b", category_id="c", is_active=True),
                    UserRSC(user_id="b", rsc_number="A"),
                ]
            )

        def isolated():
            with Session(self.engine) as db:
                yield db

        cleanup.enter_context(
            patch.dict(
                app.dependency_overrides,
                {
                    get_ict_session: isolated,
                    get_platform_session: isolated,
                },
            )
        )
        self.client = TestClient(app)
        cleanup.callback(self.client.close)

    def login(self, **changes: str):
        return self.client.post(
            AUTH + "/login", json=self.form | changes, headers={"X-CSRF-Token": "login"}
        )

    def csrf(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.client.cookies["csrf_token"]}
