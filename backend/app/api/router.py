"""All /api/v1 routers are mounted here."""

from fastapi import APIRouter

from app.api import (
    admin,
    assets,
    auth,
    estimates,
    events,
    files,
    health,
    inventory,
    maintenance,
    notifications,
    properties,
    reports,
    requests,
    scheduling,
    sla,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(properties.router)
api_router.include_router(assets.router)
api_router.include_router(requests.router)
api_router.include_router(scheduling.router)
api_router.include_router(sla.router)
api_router.include_router(maintenance.router)
api_router.include_router(reports.router)
api_router.include_router(estimates.router)
api_router.include_router(inventory.router)
api_router.include_router(files.router)
api_router.include_router(notifications.router)
api_router.include_router(events.router)
