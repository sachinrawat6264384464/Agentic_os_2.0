"""Phase P0 smoke tests for the FastAPI skeleton."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_returns_ok() -> None:
    """Verify /health returns expected liveness payload without secrets."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["llm_provider"] == "ollama"
    assert body["max_concurrent_local_llm_calls"] == 1
