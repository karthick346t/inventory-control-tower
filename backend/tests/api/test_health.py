from itertools import product
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Response
from sqlalchemy.exc import OperationalError

from app.api import health


@pytest.mark.parametrize("platform,ict", list(product([False, True], repeat=2)))
def test_readiness_checks_both_databases_independently(platform: bool, ict: bool) -> None:
    engines = [MagicMock(), MagicMock()]
    for engine, available in zip(engines, (platform, ict)):
        if available:
            connection = engine.connect.return_value.__enter__.return_value
            connection.scalar.return_value = 1
        else:
            engine.connect.side_effect = OperationalError(
                None, None, Exception("private diagnostic")
            )

    response = Response()
    with patch.multiple(health, platform_engine=engines[0], ict_engine=engines[1]):
        result = health.database_health(response)

    assert response.status_code == (200 if platform and ict else 503)
    assert result.model_dump() == {"platform": platform, "ict": ict}
    for engine in engines:
        engine.connect.assert_called_once_with()
        if engine.connect.side_effect is None:
            context = engine.connect.return_value
            query = context.__enter__.return_value.scalar.call_args.args[0]
            assert str(query) == "SELECT 1"
            context.__exit__.assert_called_once()
