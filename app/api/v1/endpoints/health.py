"""Health check and API information endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.pdf import AppInfoResponse, HealthResponse

router = APIRouter()


@router.get(
    "/",
    response_model=AppInfoResponse,
    summary="Application Information",
    description="Return basic metadata and endpoint links for the PDF to HTML Converter API.",
)
async def get_app_info(settings: Settings = Depends(get_settings)) -> AppInfoResponse:
    """Return basic application information for API consumers."""
    prefix = settings.API_V1_PREFIX.rstrip("/")
    return AppInfoResponse(
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=settings.APP_DESCRIPTION,
        docs_url="/docs",
        health_url=f"{prefix}/health",
        convert_url=f"{prefix}/pdf/convert",
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health Check",
    description="Verify that the API service is running and responsive.",
)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return current service health status."""
    return HealthResponse(
        status="healthy",
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc),
    )
