import unittest
from itertools import product
from unittest.mock import MagicMock, patch

from fastapi import Response
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from app.api import health
from app.db import session
from app.main import app


class DatabaseTests(unittest.TestCase):
    def test_readiness_checks_both_databases_independently(self) -> None:
        for platform, ict in product([False, True], repeat=2):
            with self.subTest(platform=platform, ict=ict):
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

                self.assertEqual(response.status_code, 200 if platform and ict else 503)
                self.assertEqual(result.model_dump(), {"platform": platform, "ict": ict})
                for engine in engines:
                    engine.connect.assert_called_once_with()
                    if engine.connect.side_effect is None:
                        context = engine.connect.return_value
                        query = context.__enter__.return_value.scalar.call_args.args[0]
                        self.assertEqual(str(query), "SELECT 1")
                        context.__exit__.assert_called_once()

    def test_missing_password_skips_connection(self) -> None:
        engine = MagicMock()
        engine.url.password = ""
        self.assertFalse(session.is_database_ready(engine))
        engine.connect.assert_not_called()

    def test_special_characters_survive_url_creation(self) -> None:
        secret = SecretStr("@:/?#%&+")
        engine = session._create_engine(
            host="example.invalid", port=5432, database="test", user="test", password=secret
        )
        self.addCleanup(engine.dispose)
        self.assertTrue(engine.url.password == secret.get_secret_value())
        self.assertFalse(secret.get_secret_value() in str(engine.url))

    def test_session_factories_have_separate_bindings(self) -> None:
        self.assertIsNot(session.platform_engine, session.ict_engine)
        with session.platform_session_factory() as platform, session.ict_session_factory() as ict:
            self.assertIs(platform.get_bind(), session.platform_engine)
            self.assertIs(ict.get_bind(), session.ict_engine)

    def test_failed_request_rolls_back_and_closes_session(self) -> None:
        with patch.object(session, "platform_session_factory") as factory:
            dependency = session.get_platform_session()
            db = next(dependency)
            with self.assertRaises(ValueError):
                dependency.throw(ValueError("request failed"))
            db.rollback.assert_called_once_with()
            db.commit.assert_not_called()
            factory.return_value.__exit__.assert_called_once()

    def test_success_closes_session_without_implicit_commit(self) -> None:
        with patch.object(session, "ict_session_factory") as factory:
            dependency = session.get_ict_session()
            db = next(dependency)
            with self.assertRaises(StopIteration):
                next(dependency)
            db.commit.assert_not_called()
            factory.return_value.__exit__.assert_called_once()


class LifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_is_offline_and_shutdown_disposes_both_pools(self) -> None:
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
