"""OpenAPI description of how to authenticate (for the Authorize button in /docs).

Only documentation: the real checks stay in `app/api/deps.py` (`get_auth`,
`get_org_context`). Two equivalent ways to send the session token:

- `bearerAuth`: `Authorization: Bearer <token>` (mobile app, curl, Swagger UI);
- `cookieAuth`: the httpOnly `fixflow_session` cookie set by `POST /auth/login` (web).

Every operation needs one of them, except the public ones listed below. The org is a
normal `X-Org-Id` header parameter of each org-scoped operation.
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.core.config import get_settings

PUBLIC_OPERATIONS = {
    ("get", "/api/v1/health/live"),
    ("get", "/api/v1/health/ready"),
    ("post", "/api/v1/auth/login"),
}


def install_openapi_security(app: FastAPI) -> None:
    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title, version=app.version, description=app.description, routes=app.routes
        )
        components = schema.setdefault("components", {})
        components["securitySchemes"] = {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "description": "Session token from POST /api/v1/auth/login (field `token`).",
            },
            "cookieAuth": {
                "type": "apiKey",
                "in": "cookie",
                "name": get_settings().session_cookie_name,
                "description": "httpOnly session cookie set by POST /api/v1/auth/login.",
            },
        }
        schema["security"] = [{"bearerAuth": []}, {"cookieAuth": []}]
        for path, operations in schema.get("paths", {}).items():
            for method, operation in operations.items():
                if (method, path) in PUBLIC_OPERATIONS:
                    operation["security"] = []
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi
