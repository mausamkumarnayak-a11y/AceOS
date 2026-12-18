"""Alembic environment configuration for AceOS (SQLite + Supabase PostgreSQL)."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from app.config import _normalize_database_url, get_settings
from app.db import Base, create_db_engine
from app import models  # noqa: F401 - register all 17 AceOS ORM models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# LangGraph manages its own checkpoint tables outside AceOS SQLAlchemy models.
LANGGRAPH_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
    "writes",
}


def _include_object(object_, name, type_, reflected, compare_to):
    if type_ == "table" and name in LANGGRAPH_TABLES:
        return False
    return True


def _resolved_url() -> str:
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured:
        return _normalize_database_url(configured)
    return get_settings().database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (--sql)."""
    url = _resolved_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=_include_object,
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using AceOS pooling/TLS engine configuration."""
    url = _resolved_url()
    connectable = create_db_engine(url)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                include_object=_include_object,
                render_as_batch=url.startswith("sqlite"),
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
