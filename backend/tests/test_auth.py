import unittest
from datetime import datetime, timedelta
from secrets import token_urlsafe
from time import time
from unittest.mock import patch

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, delete, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import auth
from app.core.config import settings
from app.core.security import LoginLimiter, decode, issue
from app.db.session import get_ict_session, get_platform_session
from app.main import app
from app.models import (
    Category, ICTUser, Notification, ReallocationRequest, RoleScreen, UserCategory, UserMaster, UserRSC,
)

API = settings.api_prefix
AUTH = API + "/auth"


class AuthenticationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.multiple(
            settings, app_env="local", cookie_secure=False, jwt_secret=SecretStr(token_urlsafe(48)),
            access_minutes=30, session_hours=8, login_attempts=10,
        ))
        self.enterContext(patch.object(auth, "limiter", LoginLimiter()))
        self.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(self.engine.dispose)
        self.form = {"email": "Buyer@example.test", "password": token_urlsafe(16)}
        with Session(self.engine) as db, db.begin():
            connection = db.connection()
            connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
            for model in (Category, ICTUser, Notification, ReallocationRequest, RoleScreen,
                          UserCategory, UserMaster, UserRSC):
                table = model.__table__
                columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
                connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
            db.add_all([
                UserMaster(user_id="b", user_name="Test", email=self.form["email"].lower(),
                           password_hash=PasswordHasher().hash(self.form["password"])),
                ICTUser(user_id="b", role_id=100, category_id="c"),
                RoleScreen(role_id=100, role_name="Buyer", screen_no="1"),
                RoleScreen(role_id=100, role_name="Buyer", screen_no="3"),
                RoleScreen(role_id=104, role_name="Admin", screen_no="6"),
                Category(category_id="c", category_name="Test"),
                UserCategory(user_id="b", category_id="c", is_active=True),
                UserRSC(user_id="b", rsc_number="A"),
            ])

        def isolated():
            with Session(self.engine) as db:
                yield db

        self.enterContext(patch.dict(app.dependency_overrides, {
            get_ict_session: isolated, get_platform_session: isolated,
        }))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def login(self, **changes: str):
        return self.client.post(AUTH + "/login", json=self.form | changes, headers={"X-CSRF-Token": "login"})

    def csrf(self) -> dict[str, str]:
        return {"X-CSRF-Token": self.client.cookies["csrf_token"]}

    def test_login_context_refresh_and_logout(self) -> None:
        response = self.login()
        self.assertEqual(response.status_code, 200)
        expiry = response.json()
        self.assertEqual(expiry["session_expires_at"] - expiry["access_expires_at"], 27000)
        self.assertEqual(response.headers["set-cookie"].lower().count("httponly"), 2)
        self.assertNotIn("token", response.text)
        me = self.client.get(AUTH + "/me").json()
        self.assertEqual(me["screens"], ["1", "3"])
        self.assertEqual(me["categories"], {"c": "Test"})
        self.assertEqual(me["rscs"], ["A"])
        self.assertNotIn("password", str(me))
        first = self.client.cookies["access_token"]
        refreshed = self.client.post(AUTH + "/refresh", headers=self.csrf()).json()
        self.assertEqual(refreshed["session_expires_at"], expiry["session_expires_at"])
        self.assertNotEqual(first, self.client.cookies["access_token"])
        self.assertEqual(self.client.post(AUTH + "/logout").status_code, 403)
        self.assertEqual(self.client.post(AUTH + "/logout", headers=self.csrf()).status_code, 204)
        self.assertFalse(self.client.cookies)
        self.assertEqual(self.client.get(AUTH + "/me").status_code, 401)

    def test_login_failure_and_missing_membership_are_generic(self) -> None:
        wrong = self.login(password="incorrect")
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(self.login(email="absent@example.test").json(), wrong.json())
        self.assertEqual(self.login(password="").json(), wrong.json())
        self.assertEqual(self.login(extra=self.form["password"]).json(), wrong.json())
        with self.engine.begin() as conn:
            conn.execute(delete(ICTUser))
        self.assertEqual(self.login().json(), wrong.json())
        self.assertFalse(self.client.cookies)

    def test_csrf_and_atomic_update(self) -> None:
        self.assertEqual(self.client.post(AUTH + "/login", json=self.form).status_code, 403)
        self.login()
        path = API + "/notifications/read-all"
        self.assertEqual(self.client.patch(path).status_code, 403)
        self.assertEqual(self.client.post(AUTH + "/refresh", headers={"X-CSRF-Token": "bad"}).status_code, 403)
        self.assertEqual(self.client.patch(path, headers=self.csrf() | {"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertEqual(self.client.patch(path, headers=self.csrf()).status_code, 204)

    def test_absolute_expiry_invalid_and_wrong_kind(self) -> None:
        now = int(time())
        csrf = {"X-CSRF-Token": "test"}
        def send(kind: str, token: str):
            headers = csrf | {"Cookie": f"{kind}_token={token}"}
            if kind == "access":
                return self.client.get(AUTH + "/me", headers=headers)
            return self.client.post(AUTH + "/refresh", headers=headers)

        for kind in ("refresh", "access"):
            self.assertEqual(send(kind, "invalid").status_code, 401)
            self.assertEqual(send(kind, issue("b", kind, "test", now-60, now-1)).status_code, 401)
        self.assertEqual(send("access", issue("b", "refresh", "test", now, now+60)).status_code, 401)
        self.assertEqual(send("refresh", issue("b", "access", "test", now, now+60)).status_code, 401)
        end = now + 60
        response = send("refresh", issue("b", "refresh", "test", end-28800, end))
        self.assertEqual(response.json(), {"access_expires_at": end, "session_expires_at": end})
        self.assertEqual(decode(self.client.cookies["access_token"], "access")["exp"], end)
        self.assertNotIn("refresh_token", self.client.cookies)

    def test_rate_limit_and_secure_cookie(self) -> None:
        with patch.multiple(settings, app_env="production", login_attempts=1):
            headers = self.login().headers.get_list("set-cookie")
            self.assertEqual(len(headers), 3)
            self.assertTrue(all("Secure" in value and "SameSite=strict" in value for value in headers))
            self.assertEqual(self.login().status_code, 429)

    def test_permissions_reload_for_same_token(self) -> None:
        self.login()
        for path in ("/admin/reallocations", "/leadership/options", "/officer/scope"):
            self.assertEqual(self.client.get(API + path).status_code, 403)
        path = API + "/buyer/categories"
        self.assertEqual(self.client.get(path).status_code, 200)
        with self.engine.begin() as conn:
            conn.execute(delete(RoleScreen).where(RoleScreen.screen_no == "1"))
        self.assertEqual(self.client.get(path).status_code, 403)
        with self.engine.begin() as conn:
            conn.execute(update(ICTUser).values(role_id=104))
        self.assertEqual(self.client.get(API + "/profile").status_code, 200)
        self.assertEqual(self.client.get(API + "/notifications/unread-count").status_code, 403)
        with self.engine.begin() as conn:
            conn.execute(delete(ICTUser))
        self.assertEqual(self.client.get(AUTH + "/me").status_code, 403)
        self.assertEqual(self.client.post(AUTH + "/refresh", headers=self.csrf()).status_code, 403)

    def test_independent_logins_and_session_bound_csrf(self) -> None:
        self.login()
        first_headers = self.csrf()
        other = TestClient(app)
        self.addCleanup(other.close)
        other.cookies.update(self.client.cookies)
        self.login()
        self.assertNotEqual(first_headers, self.csrf())
        self.assertEqual(self.client.post(AUTH + "/refresh", headers=first_headers).status_code, 403)
        self.assertEqual(self.client.post(AUTH + "/logout", headers=self.csrf()).status_code, 204)
        self.assertEqual(other.post(AUTH + "/refresh", headers=first_headers).status_code, 200)

    def test_temporary_category_revoked_with_same_access_cookie(self) -> None:
        today = datetime.now(app.state.business_timezone).date()
        with Session(self.engine) as db, db.begin():
            db.add_all([
                Category(category_id="temp", category_name="Cover"),
                UserCategory(user_id="b", category_id="temp", is_active=True),
                ReallocationRequest(request_id="r", requester_user_id="b", category_id="temp",
                                    from_date=today - timedelta(days=1), till_date=today, action_status="Approved"),
            ])
        self.login()
        self.assertIn("temp", self.client.get(AUTH + "/me").json()["categories"])
        with self.engine.begin() as conn:
            conn.execute(update(ReallocationRequest).values(action_status="Declined"))
        self.assertEqual(self.client.get(API + "/buyer/categories").json(), {"c": "Test"})

    def test_missing_secret_fails_closed(self) -> None:
        with patch.object(settings, "jwt_secret", SecretStr("")):
            self.assertEqual(self.login().status_code, 503)
            self.assertFalse(self.client.cookies)

    def test_all_business_routes_require_authentication(self) -> None:
        count = 0
        for path, operations in app.openapi()["paths"].items():
            if path.startswith((AUTH, API + "/health")):
                continue
            for method in operations:
                with self.subTest(path=path, method=method):
                    self.assertEqual(self.client.request(method, path).status_code, 401)
                count += 1
        self.assertEqual(count, 29)
