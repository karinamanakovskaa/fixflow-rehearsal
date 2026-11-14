"""FastAPI application entry point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.limits import BodySizeLimitMiddleware
from app.core.observability import configure_logging, install_request_id_middleware
from app.core.openapi import install_openapi_security
from app.services.events import get_broker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    yield
    # The LISTEN thread of this worker starts with the first live stream; stop it here.
    get_broker().stop()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="FixFlow API", version="0.1.0", docs_url="/docs", lifespan=lifespan)
    # Innermost first: the body limit runs inside the request-id middleware, so its 413
    # answers carry the request id too.
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_body_bytes=settings.max_body_bytes,
        max_upload_body_bytes=settings.max_upload_body_bytes,
    )
    install_request_id_middleware(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "X-Org-Id",
            "Idempotency-Key",
            "X-Request-ID",
            "Last-Event-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    install_error_handlers(app)
    app.include_router(api_router)
    install_openapi_security(app)
    return app


app = create_app()
