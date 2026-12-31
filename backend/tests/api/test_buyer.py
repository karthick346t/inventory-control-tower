from contextlib import ExitStack
from secrets import token_urlsafe
from time import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.core.security import issue
from app.db.session import get_ict_session
from app.features import buyer
from app.main import app
from tests.fixtures.auth import API, AuthenticationFixture
from tests.fixtures.buyer import DAY, NOW, TODAY, BuyerFixture


@pytest.mark.parametrize(
    "invalid",
    [
        {"due_date": (TODAY - DAY).isoformat()},
        {"due_date": (TODAY + 2 * DAY).isoformat()},
        {"markdown_percentage": None},
        {"markdown_percentage": 0},
        {"markdown_percentage": 100},
        {"markdown_percentage": 12.5},
    ],
    ids=["overdue", "after-stop-sell", "missing", "zero", "hundred", "fractional"],
)
def test_direct_dispatch_rejects_invalid_dates_and_markdown(
    buyer_data: BuyerFixture, cleanup: ExitStack, invalid: dict[str, object]
) -> None:
    (item,) = buyer_data.prepare_changes("dispatch")
    cleanup.enter_context(
        patch.dict(app.dependency_overrides, {get_ict_session: lambda: buyer_data.session})
    )
    cleanup.enter_context(patch.object(settings, "jwt_secret", SecretStr(token_urlsafe(48))))
    clock = cleanup.enter_context(patch("app.api.buyer.datetime"))
    clock.now.return_value = NOW
    client = TestClient(app)
    cleanup.callback(client.close)
    issued = int(time())
    client.cookies.set("access_token", issue("buyer", "access", "test", issued, issued + 60))
    client.headers["X-CSRF-Token"] = "test"
    url = settings.api_prefix + "/buyer/task-changes"
    form = item.model_dump(mode="json")
    assert client.post(url, json={"changes": [form | invalid]}).status_code == 422

    assert client.post(url, json={"changes": [form]}).status_code == 204

    # An existing overdue date can remain on a comment, but cannot be moved further back.
    clock.now.return_value = NOW + DAY
    edit = form | {"status": "Assigned", "updated_at": NOW.isoformat(), "comment": "Checked"}
    for invalid_edit in [{"due_date": (TODAY - DAY).isoformat()}, {"markdown_percentage": 30}]:
        assert client.post(url, json={"changes": [edit | invalid_edit]}).status_code == 422
    assert client.post(url, json={"changes": [edit]}).status_code == 204


def test_stale_review_returns_conflict(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    with patch.object(buyer, "review", side_effect=buyer.TaskConflict("Selection changed")):
        response = auth_client.client.post(
            API + "/buyer/review",
            headers=auth_client.csrf(),
            json={"task_ids": ["task-one"]},
        )
    assert response.status_code == 409
    assert response.json()["detail"] == "Selection changed"
