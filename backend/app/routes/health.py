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


@router.get("/api/ai/status")
def get_ai_status() -> dict:
    """Make one tiny AI call and report whether the AI brain works (never returns the key)."""
    import time
    from urllib.parse import urlparse

    from ..services.ai_client import AIClientError, ask_ai_json

    settings = get_settings()
    # Keep the check short so the page answers quickly even if the AI is slow.
    settings = settings.model_copy(update={"ai_timeout_seconds": 25.0})
    info = {
        "model": settings.nemotron_model,
        "provider": urlparse(settings.nvidia_base_url or "").netloc,
        "keyConfigured": bool(settings.nvidia_api_key),
    }
    started = time.monotonic()
    try:
        res = ask_ai_json(
            "Reply with JSON only.",
            'Return {"ok": true, "word": "ocean"}',
            settings=settings,
            max_tokens=200,
            retry=False,
        )
        return {**info, "ok": True, "latencySeconds": round(time.monotonic() - started, 1), "sample": str(res)[:120]}
    except AIClientError as exc:
        return {
            **info,
            "ok": False,
            "code": exc.code,
            "message": exc.message,
            "latencySeconds": round(time.monotonic() - started, 1),
        }
