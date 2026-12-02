"""FastAPI monolith entrypoint for Personal AI Workforce."""

from fastapi import FastAPI

from app.config import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Agentic_os_2.0 — Personal AI Workforce",
        version="0.1.0",
        docs_url="/docs" if settings.app_env != "prod" else None,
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

    return app


app = create_app()
