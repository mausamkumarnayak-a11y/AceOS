"""FastAPI application entry point for AceOS."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import init_db
from .routes.documents import router as documents_router
from .routes.health import router as health_router
from .routes.learning import router as learning_router
from .routes.plan import router as plan_router
from .routes.progress import router as progress_router
from .routes.runs import router as runs_router
from .routes.sample import router as sample_router
from .routes.sessions import router as sessions_router
from .routes.viva import router as viva_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    try:
        init_db()
    except Exception as exc:
        logging.getLogger("aceos.startup").warning(
            "Deferred database initialization on startup: %s",
            type(exc).__name__,
        )
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(sample_router)
    app.include_router(sessions_router)
    app.include_router(documents_router)
    app.include_router(runs_router)
    app.include_router(learning_router)
    app.include_router(plan_router)
    app.include_router(viva_router)
    app.include_router(progress_router)
    return app


app = create_app()
