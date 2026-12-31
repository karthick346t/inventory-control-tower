import pytest

from tests.fixtures.auth import API, AuthenticationFixture


def test_review_requires_nonempty_batch(auth_client: AuthenticationFixture) -> None:
    assert auth_client.login().status_code == 200
    response = auth_client.client.post(API + "/officer/review", headers=auth_client.csrf(), json=[])
    assert response.status_code == 422
