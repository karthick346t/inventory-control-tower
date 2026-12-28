from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import login, router as auth_router
from app.api.dependencies import authenticate
from app.api.reallocation import router as reallocation_router
from app.api.notifications import router as notifications_router
from app.api.officer import router as officer_router
from app.api.buyer import router as buyer_router
from app.api.completed_tasks import router as completed_tasks_router
from app.api.leadership import router as leadership_router
from app.api.vendor_performance import router as vendor_router
from app.api.health import router as health_router
from app.core.config import settings
from app.core.inventory_config import inventory_rules
from app.core.security import SecurityConfigurationError, signing_key
from app.db.session import dispose_engines
from app.features.access import AccessDenied


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if not is_local:
        signing_key()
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
    debug=settings.debug and is_local,
    docs_url="/docs" if is_local else None,
    openapi_url="/openapi.json" if is_local else None,
    redoc_url=None,
)
app.state.business_timezone = business_timezone
app.include_router(health_router, prefix=settings.api_prefix)
app.include_router(auth_router, prefix=settings.api_prefix)

protected = APIRouter(dependencies=[Depends(authenticate)])
for router in (
    officer_router, buyer_router, completed_tasks_router, vendor_router,
    leadership_router, reallocation_router, notifications_router,
):
    protected.include_router(router)
app.include_router(protected, prefix=settings.api_prefix)


@app.exception_handler(AccessDenied)
async def denied(request: Request, exc: AccessDenied) -> JSONResponse:
    return JSONResponse({"detail": "Access unavailable"}, status_code=403)


@app.exception_handler(SecurityConfigurationError)
@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Service unavailable"}, status_code=503)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI validation details can include the raw password or entire request body.
    if request.scope.get("endpoint") is login:
        return JSONResponse({"detail": "Invalid email or password"}, status_code=401)
    return await request_validation_exception_handler(request, exc)
