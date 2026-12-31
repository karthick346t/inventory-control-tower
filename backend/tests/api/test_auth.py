from contextlib import ExitStack
from time import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete

from app.core.config import settings
from app.core.security import decode, issue
from app.main import app
from app.models import ICTUser
from tests.fixtures.auth import AUTH, AuthenticationFixture


def test_login_context_refresh_and_logout(auth_client: AuthenticationFixture) -> None:
    response = auth_client.login()
    assert response.status_code == 200
    expiry = response.json()
    assert expiry["session_expires_at"] - expiry["access_expires_at"] == 27000
    assert response.headers["set-cookie"].lower().count("httponly") == 2
    assert "token" not in response.text
    me = auth_client.client.get(AUTH + "/me").json()
    assert me["screens"] == ["1", "3"]
    assert me["categories"] == {"c": "Test"}
    assert me["rscs"] == ["A"]
    assert "password" not in str(me)
    first = auth_client.client.cookies["access_token"]
    refreshed = auth_client.client.post(AUTH + "/refresh", headers=auth_client.csrf()).json()
    assert refreshed["session_expires_at"] == expiry["session_expires_at"]
    assert first != auth_client.client.cookies["access_token"]
    assert auth_client.client.post(AUTH + "/logout").status_code == 403
    assert auth_client.client.post(AUTH + "/logout", headers=auth_client.csrf()).status_code == 204
    assert not auth_client.client.cookies
    assert auth_client.client.get(AUTH + "/me").status_code == 401


def test_login_failure_and_missing_membership_are_generic(
    auth_client: AuthenticationFixture,
) -> None:
    wrong = auth_client.login(password="incorrect")
    assert wrong.status_code == 401
    assert auth_client.login(email="absent@example.test").json() == wrong.json()
    assert auth_client.login(password="").json() == wrong.json()
    assert auth_client.login(extra=auth_client.form["password"]).json() == wrong.json()
    with auth_client.engine.begin() as conn:
        conn.execute(delete(ICTUser))
    assert auth_client.login().json() == wrong.json()
    assert not auth_client.client.cookies


def test_absolute_expiry_invalid_and_wrong_kind(auth_client: AuthenticationFixture) -> None:
    now = int(time())
    csrf = {"X-CSRF-Token": "test"}

    def send(kind: str, token: str):
        headers = csrf | {"Cookie": f"{kind}_token={token}"}
        if kind == "access":
            return auth_client.client.get(AUTH + "/me", headers=headers)
        return auth_client.client.post(AUTH + "/refresh", headers=headers)

    for kind in ("refresh", "access"):
        assert send(kind, "invalid").status_code == 401
        assert send(kind, issue("b", kind, "test", now - 60, now - 1)).status_code == 401
    assert send("access", issue("b", "refresh", "test", now, now + 60)).status_code == 401
    assert send("refresh", issue("b", "access", "test", now, now + 60)).status_code == 401
    end = now + 60
    response = send("refresh", issue("b", "refresh", "test", end - 28800, end))
    assert response.json() == {"access_expires_at": end, "session_expires_at": end}
    assert decode(auth_client.client.cookies["access_token"], "access")["exp"] == end
    assert "refresh_token" not in auth_client.client.cookies


def test_rate_limit_and_secure_cookie(auth_client: AuthenticationFixture) -> None:
    with patch.multiple(settings, app_env="production", login_attempts=1):
        headers = auth_client.login().headers.get_list("set-cookie")
        assert len(headers) == 3
        assert all(("Secure" in value and "SameSite=strict" in value for value in headers))
        assert auth_client.login().status_code == 429


def test_independent_logins_and_session_bound_csrf(
    auth_client: AuthenticationFixture, cleanup: ExitStack
) -> None:
    auth_client.login()
    first_headers = auth_client.csrf()
    other = TestClient(app)
    cleanup.callback(other.close)
    other.cookies.update(auth_client.client.cookies)
    auth_client.login()
    assert first_headers != auth_client.csrf()
    assert auth_client.client.post(AUTH + "/refresh", headers=first_headers).status_code == 403
    assert auth_client.client.post(AUTH + "/logout", headers=auth_client.csrf()).status_code == 204
    assert other.post(AUTH + "/refresh", headers=first_headers).status_code == 200


def test_missing_secret_fails_closed(auth_client: AuthenticationFixture) -> None:
    with patch.object(settings, "jwt_secret", SecretStr("")):
        assert auth_client.login().status_code == 503
        assert not auth_client.client.cookies
