import pytest

from app.main import app
from tests.fixtures.auth import API, AUTH, AuthenticationFixture

BUSINESS_OPERATIONS = [
    (path, method)
    for path, operations in app.openapi()["paths"].items()
    if not path.startswith((AUTH, API + "/health"))
    for method in operations
]


def test_csrf_and_atomic_update(auth_client: AuthenticationFixture) -> None:
    assert auth_client.client.post(AUTH + "/login", json=auth_client.form).status_code == 403
    auth_client.login()
    path = API + "/notifications/read-all"
    assert auth_client.client.patch(path).status_code == 403
    assert (
        auth_client.client.post(AUTH + "/refresh", headers={"X-CSRF-Token": "bad"}).status_code
        == 403
    )
    assert (
        auth_client.client.patch(
            path, headers=auth_client.csrf() | {"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )
    assert auth_client.client.patch(path, headers=auth_client.csrf()).status_code == 204


@pytest.mark.parametrize("path,method", BUSINESS_OPERATIONS)
def test_all_business_routes_require_authentication(
    auth_client: AuthenticationFixture, path: str, method: str
) -> None:
    assert len(BUSINESS_OPERATIONS) == 29
    assert auth_client.client.request(method, path).status_code == 401
