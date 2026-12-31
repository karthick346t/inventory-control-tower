from unittest.mock import Mock, patch

import pytest

from app.features.auth import verify_login
from app.schemas.auth import Login


def test_unknown_account_still_verifies_without_fetching_membership() -> None:
    form = Login(email="missing@example.test", password="synthetic")
    with (
        patch("app.features.auth.credentials", return_value=None),
        patch("app.features.auth.password_matches", return_value=False) as verify,
        patch("app.features.auth.membership") as membership,
    ):
        assert verify_login(Mock(), Mock(), form) is None
        verify.assert_called_once_with(None, form.password.get_secret_value())
        membership.assert_not_called()
