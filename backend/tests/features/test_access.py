from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.main import app
from app.models import Category, ICTUser, ReallocationRequest, RoleScreen, UserCategory
from tests.fixtures.auth import API, AUTH, AuthenticationFixture


def test_permissions_reload_for_same_token(auth_client: AuthenticationFixture) -> None:
    auth_client.login()
    for path in ("/admin/reallocations", "/leadership/options", "/officer/scope"):
        assert auth_client.client.get(API + path).status_code == 403
    path = API + "/buyer/categories"
    assert auth_client.client.get(path).status_code == 200
    with auth_client.engine.begin() as conn:
        conn.execute(delete(RoleScreen).where(RoleScreen.screen_no == "1"))
    assert auth_client.client.get(path).status_code == 403
    with auth_client.engine.begin() as conn:
        conn.execute(update(ICTUser).values(role_id=104))
    assert auth_client.client.get(API + "/profile").status_code == 200
    assert auth_client.client.get(API + "/notifications/unread-count").status_code == 403
    with auth_client.engine.begin() as conn:
        conn.execute(delete(ICTUser))
    assert auth_client.client.get(AUTH + "/me").status_code == 403
    assert auth_client.client.post(AUTH + "/refresh", headers=auth_client.csrf()).status_code == 403


def test_temporary_category_revoked_with_same_access_cookie(
    auth_client: AuthenticationFixture,
) -> None:
    today = datetime.now(app.state.business_timezone).date()
    with Session(auth_client.engine) as db, db.begin():
        db.add_all(
            [
                Category(category_id="temp", category_name="Cover"),
                UserCategory(user_id="b", category_id="temp", is_active=True),
                ReallocationRequest(
                    request_id="r",
                    requester_user_id="b",
                    category_id="temp",
                    from_date=today - timedelta(days=1),
                    till_date=today,
                    action_status="Approved",
                ),
            ]
        )
    auth_client.login()
    assert "temp" in auth_client.client.get(AUTH + "/me").json()["categories"]
    with auth_client.engine.begin() as conn:
        conn.execute(update(ReallocationRequest).values(action_status="Declined"))
    assert auth_client.client.get(API + "/buyer/categories").json() == {"c": "Test"}
