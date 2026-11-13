"""All /api/v1 routers are mounted here."""

from fastapi import APIRouter

from app.api import admin, assets, auth, health, properties, requests, scheduling

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(properties.router)
api_router.include_router(assets.router)
api_router.include_router(requests.router)
api_router.include_router(scheduling.router)
