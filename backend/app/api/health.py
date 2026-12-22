from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.db.session import ict_engine, is_database_ready, platform_engine
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter()


@router.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(
        status="healthy",
        application=settings.app_name,
        version=settings.app_version,
    )


@router.get("/health/db", responses={503: {"model": DatabaseHealthResponse}})
def database_health(response: Response) -> DatabaseHealthResponse:
    readiness = DatabaseHealthResponse(
        platform=is_database_ready(platform_engine),
        ict=is_database_ready(ict_engine),
    )
    if not (readiness.platform and readiness.ict):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return readiness
