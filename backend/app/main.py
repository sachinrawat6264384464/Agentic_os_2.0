"""FastAPI monolith entrypoint for Personal AI Workforce (Agentic_os_2.0)."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.auth import router as auth_router
from app.api.v1.core_routes import router as core_router
from app.api.v1.ws_routes import router as ws_router
from app.config import get_settings
from app.core.logging import configure_logging
from app.db.session import create_all_tables, get_session_factory, init_engine, seed_core_workforce
from app.skills.registry import seed_baseline_skills


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize DB tables, seed the 9 core agents, and materialize 23 baseline skills."""
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = init_engine(settings.database_url)
    create_all_tables(engine)
    factory = get_session_factory()
    with factory() as db:
        seed_core_workforce(db)
        seed_baseline_skills(db, Path(settings.skills_dir))
    yield


def create_app(enable_lifespan: bool = True) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Agentic_os_2.0 — Personal AI Workforce",
        version="0.2.0",
        docs_url="/docs" if settings.app_env != "prod" else None,
        lifespan=lifespan if enable_lifespan else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:13000",
            "http://127.0.0.1:13000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["system"])
    def health() -> dict[str, object]:
        """Return lightweight liveness status without leaking secrets."""
        return {
            "status": "ok",
            "app": settings.app_name,
            "env": settings.app_env,
            "llm_provider": settings.llm_provider,
            "ollama_chat_model": settings.ollama_chat_model,
            "max_concurrent_local_llm_calls": settings.max_concurrent_local_llm_calls,
        }

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(core_router, prefix="/api/v1")
    app.include_router(ws_router, prefix="/api/v1")
    return app


app = create_app()
