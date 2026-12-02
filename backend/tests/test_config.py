"""Phase P0 unit tests for settings and FastAPI route registration."""

from app.config import Settings
from app.main import app


def test_default_settings_for_8gb_ollama_local_pg() -> None:
    """Verify safe defaults for Ollama concurrency and local Postgres."""
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "ollama"
    assert settings.max_concurrent_local_llm_calls == 1
    assert settings.ollama_chat_model == "qwen2.5:3b"
    assert "localhost:5432" in settings.database_url


def test_health_route_registered_and_callable() -> None:
    """Verify /health route is registered and returns expected liveness dict."""
    route = next(r for r in app.routes if getattr(r, "path", None) == "/health")
    payload = route.endpoint()
    assert payload["status"] == "ok"
    assert payload["llm_provider"] == "ollama"
    assert payload["max_concurrent_local_llm_calls"] == 1
