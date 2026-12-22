from collections.abc import Iterator

from pydantic import SecretStr
from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def _create_engine(
    *, host: str, port: int, database: str, user: str, password: SecretStr
) -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        host=host,
        port=port,
        database=database,
        username=user,
        password=password.get_secret_value(),
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
    )


platform_engine = _create_engine(
    host=settings.platform_db_host,
    port=settings.platform_db_port,
    database=settings.platform_db_name,
    user=settings.platform_db_user,
    password=settings.platform_db_password,
)
ict_engine = _create_engine(
    host=settings.ict_db_host,
    port=settings.ict_db_port,
    database=settings.ict_db_name,
    user=settings.ict_db_user,
    password=settings.ict_db_password,
)

platform_session_factory = sessionmaker(bind=platform_engine)
ict_session_factory = sessionmaker(bind=ict_engine)


def _session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    with factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


def get_platform_session() -> Iterator[Session]:
    yield from _session_scope(platform_session_factory)


def get_ict_session() -> Iterator[Session]:
    yield from _session_scope(ict_session_factory)


def is_database_ready(engine: Engine) -> bool:
    """Skip unconfigured connections and keep driver errors out of HTTP responses."""
    if not engine.url.password:
        return False
    try:
        with engine.connect() as connection:
            return connection.scalar(text("SELECT 1")) == 1
    except SQLAlchemyError:
        return False


def dispose_engines() -> None:
    try:
        platform_engine.dispose()
    finally:
        ict_engine.dispose()
