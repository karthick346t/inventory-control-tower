from unittest.mock import patch

import pytest

from app.api import health
from app.db import session
from app.main import app


@pytest.mark.anyio
async def test_startup_is_offline_and_shutdown_disposes_both_pools() -> None:
    with (
        patch("psycopg.connect", side_effect=AssertionError) as connect,
        patch.object(session.platform_engine, "dispose") as platform_dispose,
        patch.object(session.ict_engine, "dispose") as ict_dispose,
    ):
        async with app.router.lifespan_context(app):
            await health.health()
            connect.assert_not_called()
        platform_dispose.assert_called_once_with()
        ict_dispose.assert_called_once_with()
