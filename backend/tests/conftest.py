"""Test fixtures. Tests run against a real PostgreSQL database named *_test.

TEST_DATABASE_URL must point to a database whose name ends with `_test`;
the suite refuses to run otherwise so it can never touch real data.
The database is created if missing and migrated to head once per session.
"""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_db, make_engine
from app.main import app

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TEST_URL = "postgresql+psycopg://fixflow:fixflow_demo_password@localhost:5432/fixflow_test"


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_URL)
    name = make_url(url).database or ""
    if not name.endswith("_test"):
        pytest.exit(
            f"Refusing to run: TEST_DATABASE_URL database {name!r} must end with '_test'",
            returncode=2,
        )
    return url


def pytest_configure(config: pytest.Config) -> None:
    """Validate the test DB name before any test is collected or run."""
    _test_database_url()


def _ensure_database_exists(url: str) -> None:
    parsed = make_url(url)
    admin = make_engine(
        parsed.set(database="postgres").render_as_string(hide_password=False)
    ).execution_options(isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": parsed.database}
            ).first()
            if not exists:
                # Name is validated above (ends with _test); quote it as an identifier.
                conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def db_url() -> str:
    url = _test_database_url()
    _ensure_database_exists(url)
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")
    return url


@pytest.fixture(scope="session")
def db_engine(db_url: str) -> Iterator[Engine]:
    engine = make_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def client(db_engine: Engine) -> Iterator[TestClient]:
    """API client whose requests use the test database."""
    factory = sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)

    def _get_test_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_test_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
