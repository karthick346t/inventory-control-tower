import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_reject_overlong_task_id(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.get(API + "/completed-tasks/" + "A" * 51)
    assert response.status_code == 422
