import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_buyer_cannot_decide_request(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.patch(
        API + "/admin/reallocations/missing",
        headers=auth_client.csrf(),
        json={"decision": "Approved", "expected_status": "Pending"},
    )
    assert response.status_code == 403
