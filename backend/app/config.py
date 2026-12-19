"""Application configuration loaded from environment variables."""

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel
from sqlalchemy.engine import make_url

# Load .env from backend directory if present
BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


def _parse_cors_origins(raw: str | None) -> list[str]:
    default_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    if not raw:
        return default_origins
    parsed = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return parsed or default_origins


def _normalize_database_url(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        default_db = (BACKEND_DIR / "aceos.db").as_posix()
        return f"sqlite:///{default_db}"
    if cleaned.startswith("postgres://"):
        return cleaned.replace("postgres://", "postgresql+psycopg://", 1)
    if cleaned.startswith("postgresql://"):
        return cleaned.replace("postgresql://", "postgresql+psycopg://", 1)
    return cleaned


def to_psycopg_dsn(database_url: str, default_sslmode: str | None = "require") -> str:
    """Convert a SQLAlchemy PostgreSQL URL into a safely escaped libpq/psycopg DSN."""
    cleaned = (database_url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("postgres://"):
        cleaned = cleaned.replace("postgres://", "postgresql://", 1)

    parsed = make_url(cleaned)
    query = dict(parsed.query)
    if parsed.drivername.startswith("postgresql") and default_sslmode:
        host = (parsed.host or "").lower()
        if host not in {"localhost", "127.0.0.1", "::1", ""} and "sslmode" not in query:
            query["sslmode"] = default_sslmode
    pg_url = parsed.set(drivername="postgresql", query=query)
    return pg_url.render_as_string(hide_password=False)


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseModel):
    app_name: str = "AceOS Backend"
    app_version: str = "0.2.1"
    environment: str = "development"
    database_url: str
    cors_origins: list[str]
    upload_dir: str

    # Ingestion & validation limits
    max_upload_size_mb: int = 25
    max_sources_per_session: int = 10
    max_pdf_pages: int = 150
    max_media_duration_seconds: int = 1800
    chunk_size: int = 900
    chunk_overlap: int = 150

    # Optional OCR / Media transcription configuration
    ocr_enabled: bool = True
    tesseract_cmd: str = ""
    whisper_model: str = "tiny"
    whisper_compute_type: str = "int8"
    ffmpeg_path: str = ""

    # URL / SSRF protection limits
    url_timeout_seconds: float = 15.0
    max_url_response_bytes: int = 2 * 1024 * 1024
    max_url_redirects: int = 3

    # PostgreSQL pooling & TLS settings (ignored when using SQLite)
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle: int = 300
    db_pool_timeout: int = 30
    db_sslmode: str = "require"

    # LangGraph research checkpointing & SSE limits
    langgraph_checkpoint_db: str = ""
    langgraph_checkpoint_url: str = ""
    sse_poll_interval_seconds: float = 1.0
    sse_heartbeat_seconds: float = 15.0

    # NVIDIA Nemotron AI config
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nemotron_model: str = "nvidia/llama-3.1-nemotron-70b-instruct"
    ai_timeout_seconds: float = 60.0
    ai_temperature: float = 0.6
    ai_max_tokens: int = 4000
    ai_use_json_response_format: bool = False
    # Optional: "minimal" / "low" / "medium" / "high". Empty = provider default.
    # Lower values make thinking models (e.g. Gemini) answer faster.
    ai_reasoning_effort: str = ""
    yt_proxy_user: str = ""
    yt_proxy_pass: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings(
        environment=os.getenv("ENVIRONMENT", "development"),
        database_url=_normalize_database_url(os.getenv("DATABASE_URL")),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
        upload_dir=os.getenv("UPLOAD_DIR", str(BACKEND_DIR / "uploads")),
        max_upload_size_mb=int(os.getenv("MAX_UPLOAD_SIZE_MB", "25")),
        max_sources_per_session=int(os.getenv("MAX_SOURCES_PER_SESSION", "10")),
        max_pdf_pages=int(os.getenv("MAX_PDF_PAGES", "150")),
        max_media_duration_seconds=int(os.getenv("MAX_MEDIA_DURATION_SECONDS", "1800")),
        chunk_size=int(os.getenv("CHUNK_SIZE", "900")),
        chunk_overlap=int(os.getenv("CHUNK_OVERLAP", "150")),
        ocr_enabled=_parse_bool(os.getenv("OCR_ENABLED"), default=True),
        tesseract_cmd=os.getenv("TESSERACT_CMD", "").strip(),
        whisper_model=os.getenv("WHISPER_MODEL", "tiny").strip(),
        whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip(),
        ffmpeg_path=os.getenv("FFMPEG_PATH", "").strip(),
        url_timeout_seconds=float(os.getenv("URL_TIMEOUT_SECONDS", "15.0")),
        max_url_response_bytes=int(os.getenv("MAX_URL_RESPONSE_BYTES", str(2 * 1024 * 1024))),
        max_url_redirects=int(os.getenv("MAX_URL_REDIRECTS", "3")),
        db_pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        db_max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        db_pool_recycle=int(os.getenv("DB_POOL_RECYCLE", "300")),
        db_pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
        db_sslmode=os.getenv("DB_SSLMODE", "require").strip(),
        langgraph_checkpoint_db=os.getenv(
            "LANGGRAPH_CHECKPOINT_DB", str(BACKEND_DIR / "aceos_checkpoints.db")
        ).strip(),
        langgraph_checkpoint_url=os.getenv("LANGGRAPH_CHECKPOINT_URL", "").strip(),
        sse_poll_interval_seconds=float(os.getenv("SSE_POLL_INTERVAL_SECONDS", "1.0")),
        sse_heartbeat_seconds=float(os.getenv("SSE_HEARTBEAT_SECONDS", "15.0")),
        nvidia_api_key=os.getenv("NVIDIA_API_KEY", "").strip(),
        nvidia_base_url=os.getenv(
            "NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"
        ).strip(),
        nemotron_model=os.getenv(
            "NEMOTRON_MODEL", "nvidia/llama-3.1-nemotron-70b-instruct"
        ).strip(),
        ai_timeout_seconds=float(os.getenv("AI_TIMEOUT_SECONDS", "60.0")),
        ai_temperature=float(os.getenv("AI_TEMPERATURE", "0.6")),
        ai_max_tokens=int(os.getenv("AI_MAX_TOKENS", "4000")),
        ai_use_json_response_format=_parse_bool(
            os.getenv("AI_USE_JSON_RESPONSE_FORMAT"), default=False
        ),
        ai_reasoning_effort=os.getenv("AI_REASONING_EFFORT", "").strip().lower(),
        yt_proxy_user=os.getenv("YT_PROXY_USER", "").strip(),
        yt_proxy_pass=os.getenv("YT_PROXY_PASS", "").strip(),
    )
