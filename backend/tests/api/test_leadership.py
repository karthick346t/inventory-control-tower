import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_reject_invalid_report_month(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.get(API + "/leadership/insights?month=13")
    assert response.status_code == 422
