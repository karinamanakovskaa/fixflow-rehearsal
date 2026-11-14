"""OpenAPI security schemes (Authorize in /docs) and the request body limit (SEC-04)."""

from collections.abc import Iterator

from fastapi.testclient import TestClient

from app.core.config import get_settings

API = "/api/v1"


def test_openapi_describes_bearer_and_cookie_auth(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert schemes["bearerAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "description": schemes["bearerAuth"]["description"],
    }
    assert schemes["cookieAuth"]["type"] == "apiKey"
    assert schemes["cookieAuth"]["in"] == "cookie"
    assert schemes["cookieAuth"]["name"] == get_settings().session_cookie_name
    assert schema["security"] == [{"bearerAuth": []}, {"cookieAuth": []}]
    paths = schema["paths"]
    # Public operations opt out; protected ones inherit the global requirement.
    assert paths[f"{API}/auth/login"]["post"]["security"] == []
    assert paths[f"{API}/health/ready"]["get"]["security"] == []
    assert "security" not in paths[f"{API}/me"]["get"]
    assert "security" not in paths[f"{API}/requests/{{request_id}}/files"]["post"]


def test_docs_page_is_served(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200


def test_oversized_json_body_is_413(client: TestClient) -> None:
    limit = get_settings().max_body_bytes
    body = b'{"email": "' + b"a" * limit + b'@x.kg", "password": "x"}'
    resp = client.post(
        f"{API}/auth/login", content=body, headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 413
    error = resp.json()["error"]
    assert error["code"] == "PAYLOAD_TOO_LARGE"
    assert error["details"]["max_bytes"] == limit


def test_oversized_chunked_body_without_length_is_413(client: TestClient) -> None:
    limit = get_settings().max_body_bytes

    def chunks() -> Iterator[bytes]:
        for _ in range(limit // 65536 + 2):
            yield b"x" * 65536

    resp = client.post(
        f"{API}/auth/login", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_normal_body_is_not_affected(client: TestClient) -> None:
    resp = client.post(f"{API}/auth/login", json={"email": "nobody@x.kg", "password": "wrong"})
    assert resp.status_code == 401
