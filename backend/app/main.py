from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from fastapi import FastAPI

from app.api.buyer import router as buyer_router
from app.api.completed_tasks import router as completed_tasks_router
from app.api.leadership import router as leadership_router
from app.api.vendor_performance import router as vendor_router
from app.api.health import router as health_router
from app.core.config import settings
from app.core.inventory_config import inventory_rules
from app.db.session import dispose_engines


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        dispose_engines()


business_timezone = ZoneInfo(inventory_rules.business_clock.local_timezone)

is_local = settings.app_env == "local"
app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    docs_url="/docs" if is_local else None,
    openapi_url="/openapi.json" if is_local else None,
    redoc_url=None,
)
app.state.business_timezone = business_timezone
app.include_router(buyer_router, prefix=settings.api_prefix)
app.include_router(completed_tasks_router, prefix=settings.api_prefix)
app.include_router(vendor_router, prefix=settings.api_prefix)
app.include_router(leadership_router, prefix=settings.api_prefix)
app.include_router(health_router, prefix=settings.api_prefix)
