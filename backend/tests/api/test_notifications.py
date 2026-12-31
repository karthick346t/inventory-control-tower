import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_unknown_notification_is_unavailable(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.patch(
        API + "/notifications/missing/read", headers=auth_client.csrf()
    )
    assert response.status_code == 404
