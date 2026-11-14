"""Liveness and readiness probes (TECH-07, API-08)."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db import get_db

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger("fixflow.health")


@router.get("/live")
def live() -> dict[str, str]:
    """The process is up. Does not touch the database."""
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    """The API can serve traffic: the database answers `SELECT 1`. Otherwise 503."""
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        logger.warning("readiness check failed: %s", type(exc).__name__)
        raise ApiError(503, "DB_UNAVAILABLE", "Database is not reachable") from exc
    return {"status": "ok", "database": "ok"}
