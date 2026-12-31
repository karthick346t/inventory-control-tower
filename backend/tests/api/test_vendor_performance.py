import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_buyer_without_vendor_screen_is_denied(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.get(API + "/vendor-performance")
    assert response.status_code == 403
