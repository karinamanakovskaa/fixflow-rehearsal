"""Safety nets of the error handlers: a race PostgreSQL resolves by aborting a transaction
is a retryable 409, never a 500 (SEC-07, API error contract)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import errors as pg_errors
from sqlalchemy.exc import OperationalError

from app.core.errors import install_error_handlers


def _app_raising(orig: Exception) -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise OperationalError("INSERT INTO assignments ...", {"secret": "x"}, orig)

    return TestClient(app, raise_server_exceptions=False)


def test_deadlock_is_a_conflict_not_a_server_error() -> None:
    resp = _app_raising(pg_errors.DeadlockDetected("deadlock detected")).get("/boom")
    assert resp.status_code == 409
    body = resp.json()
    assert body["error"]["code"] == "CONCURRENT_UPDATE"
    assert "secret" not in resp.text and "INSERT" not in resp.text


def test_serialization_failure_is_a_conflict() -> None:
    resp = _app_raising(pg_errors.SerializationFailure("could not serialize")).get("/boom")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CONCURRENT_UPDATE"


def test_other_operational_errors_stay_internal_errors() -> None:
    resp = _app_raising(pg_errors.AdminShutdown("terminating connection")).get("/boom")
    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "INTERNAL_ERROR"
