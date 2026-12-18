"""SQLAlchemy 2.x database engine, session factory, and initialization."""

from collections.abc import Generator
from sqlalchemy import create_engine, event, inspect as sa_inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from .config import _normalize_database_url, get_settings


class Base(DeclarativeBase):
    """Base declarative class for all AceOS ORM models."""


def create_db_engine(database_url: str | None = None):
    settings = get_settings()
    url = _normalize_database_url(database_url) if database_url else settings.database_url
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    parsed = make_url(url)
    host = (parsed.host or "").lower()
    connect_args: dict = {"connect_timeout": 10}
    if (
        settings.db_sslmode
        and "sslmode" not in parsed.query
        and host not in {"localhost", "127.0.0.1", "::1", ""}
    ):
        connect_args["sslmode"] = settings.db_sslmode

    return create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=settings.db_pool_recycle,
        pool_timeout=settings.db_pool_timeout,
    )


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_additive_columns(target_engine) -> None:
    """Safely add additive columns if an existing database pre-dates recent schema additions."""
    additive_columns = {
        "documents": [
            ("file_size_bytes", "INTEGER"),
            ("sha256_hash", "VARCHAR(64)"),
            ("extraction_status", "VARCHAR(32) DEFAULT 'completed'"),
            ("extraction_note", "VARCHAR(500)"),
        ],
        "document_chunks": [
            ("chunk_order", "INTEGER DEFAULT 0"),
        ],
        "research_runs": [
            ("approval_request_json", "JSON"),
            ("ask_user_json", "JSON"),
            ("state_json", "JSON"),
            ("idempotency_key", "VARCHAR(128)"),
            ("error_message", "TEXT"),
        ],
        "research_reports": [
            ("sources_catalog_json", "JSON DEFAULT '{}'"),
            ("follow_ups_json", "JSON DEFAULT '[]'"),
        ],
        "study_plans": [
            ("daily_hours", "FLOAT DEFAULT 4.0"),
        ],
        "study_tasks": [
            ("day_date", "VARCHAR(32)"),
            ("priority", "VARCHAR(16) DEFAULT 'medium'"),
            ("task_type", "VARCHAR(32) DEFAULT 'study'"),
        ],
        "quiz_attempts": [
            ("explanation", "TEXT DEFAULT ''"),
        ],
        "viva_sessions": [
            ("questions_json", "JSON DEFAULT '[]'"),
        ],
        "viva_answers": [
            ("feedback", "TEXT DEFAULT ''"),
            ("citations_json", "JSON DEFAULT '[]'"),
        ],
    }

    with target_engine.begin() as conn:
        if target_engine.dialect.name == "postgresql":
            rows = conn.execute(
                text(
                    "SELECT table_name, column_name "
                    "FROM information_schema.columns "
                    "WHERE table_schema = current_schema()"
                )
            ).fetchall()
            cols_by_table: dict[str, set[str]] = {}
            for tbl, col in rows:
                cols_by_table.setdefault(tbl, set()).add(col)
            for table_name, columns in additive_columns.items():
                existing = cols_by_table.get(table_name)
                if existing is None:
                    continue
                for col_name, col_type in columns:
                    if col_name not in existing:
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {col_type}"))
            return

        inspector = sa_inspect(conn)
        existing_tables = set(inspector.get_table_names())
        for table_name, columns in additive_columns.items():
            if table_name not in existing_tables:
                continue
            existing = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_type in columns:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))


def init_db(target_engine=None) -> None:
    """Create all database tables if they do not exist."""
    from . import models  # noqa: F401 - ensures models are registered on Base.metadata

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _ensure_additive_columns(eng)


def check_db_connection() -> bool:
    """Verify database connectivity."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
