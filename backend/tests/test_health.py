"""Health endpoints (TECH-07, API-08) and the first migration."""

from collections.abc import Iterator

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_db, make_engine
from app.main import app

# Port 1 on localhost: nothing listens there, so the connection is refused immediately.
UNREACHABLE_DB_URL = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/missing_test"


def test_live_returns_ok_without_database() -> None:
    with TestClient(app) as c:
        resp = c.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ready_returns_ok_when_database_answers(client: TestClient) -> None:
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok"}


def test_ready_returns_503_when_database_is_down() -> None:
    engine = make_engine(UNREACHABLE_DB_URL, connect_timeout=1)
    factory = sessionmaker(bind=engine)

    def _broken_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _broken_db
    try:
        with TestClient(app) as c:
            resp = c.get("/api/v1/health/ready", headers={"X-Request-ID": "probe-123"})
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "DB_UNAVAILABLE"
    assert body["error"]["request_id"] == "probe-123"
    assert resp.headers["X-Request-ID"] == "probe-123"


def test_every_response_has_a_generated_request_id() -> None:
    with TestClient(app) as c:
        resp = c.get("/api/v1/health/live", headers={"X-Request-ID": "bad id with spaces"})
    rid = resp.headers["X-Request-ID"]
    assert rid != "bad id with spaces"
    assert len(rid) == 32


def test_unknown_route_uses_error_envelope() -> None:
    with TestClient(app) as c:
        resp = c.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_first_migration_enables_btree_gist(db_engine: Engine) -> None:
    with db_engine.connect() as conn:
        found = conn.execute(
            text("SELECT extname FROM pg_extension WHERE extname = 'btree_gist'")
        ).scalar_one_or_none()
    assert found == "btree_gist"
