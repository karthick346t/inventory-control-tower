from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest
from pydantic import SecretStr

from app.db import session


def test_missing_password_skips_connection() -> None:
    engine = MagicMock()
    engine.url.password = ""
    assert not session.is_database_ready(engine)
    engine.connect.assert_not_called()


def test_special_characters_survive_url_creation(cleanup: ExitStack) -> None:
    secret = SecretStr("@:/?#%&+")
    engine = session._create_engine(
        host="example.invalid", port=5432, database="test", user="test", password=secret
    )
    cleanup.callback(engine.dispose)
    assert engine.url.password == secret.get_secret_value()
    assert not secret.get_secret_value() in str(engine.url)


def test_session_factories_have_separate_bindings() -> None:
    assert session.platform_engine is not session.ict_engine
    with session.platform_session_factory() as platform, session.ict_session_factory() as ict:
        assert platform.get_bind() is session.platform_engine
        assert ict.get_bind() is session.ict_engine


def test_failed_request_rolls_back_and_closes_session() -> None:
    with patch.object(session, "platform_session_factory") as factory:
        dependency = session.get_platform_session()
        db = next(dependency)
        with pytest.raises(ValueError):
            dependency.throw(ValueError("request failed"))
        db.rollback.assert_called_once_with()
        db.commit.assert_not_called()
        factory.return_value.__exit__.assert_called_once()


def test_success_closes_session_without_implicit_commit() -> None:
    with patch.object(session, "ict_session_factory") as factory:
        dependency = session.get_ict_session()
        db = next(dependency)
        with pytest.raises(StopIteration):
            next(dependency)
        db.commit.assert_not_called()
        factory.return_value.__exit__.assert_called_once()
