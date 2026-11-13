"""All /api/v1 routers are mounted here."""

from fastapi import APIRouter

from app.api import admin, auth, health

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
