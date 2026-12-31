from unittest.mock import patch

import pytest

from app.core.config import settings
from app.core.security import LoginLimiter


def test_independent_addresses_and_window_expiry() -> None:
    limiter = LoginLimiter()
    with (
        patch.multiple(settings, login_attempts=1, login_window_seconds=60),
        patch("app.core.security.monotonic", side_effect=[0, 59, 59, 60]),
    ):
        assert limiter.allow("first")
        assert not limiter.allow("first")
        assert limiter.allow("second")
        assert limiter.allow("first")
