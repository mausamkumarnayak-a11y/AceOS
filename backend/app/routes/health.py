"""Health check endpoint."""

from fastapi import APIRouter
from ..config import get_settings
from ..db import check_db_connection
from ..schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return service status, database connectivity, and whether AI credentials are configured."""
    settings = get_settings()
    db_status = "connected"
    try:
        check_db_connection()
    except Exception:
        db_status = "error"

    return HealthResponse(
        status="ok" if db_status == "connected" else "degraded",
        service="aceos-backend",
        version=settings.app_version,
        environment=settings.environment,
        database=db_status,
        ai_configured=bool(settings.nvidia_api_key),
    )
