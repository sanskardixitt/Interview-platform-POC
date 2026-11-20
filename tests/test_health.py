from fastapi.testclient import TestClient

from app.main import app


def test_health_route_reports_unconfigured_database(monkeypatch) -> None:
    import app.main as main_module

    monkeypatch.setattr(
        main_module,
        "collect_health",
        lambda: {
            "database": "unconfigured",
            "ollama": "ok",
            "details": {
                "database": "DATABASE_URL is not configured.",
                "ollama": "Ollama is reachable.",
            },
        },
    )
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "unconfigured"


def test_application_database_has_no_implicit_memory_fallback() -> None:
    from app.config import DATABASE_URL

    assert DATABASE_URL not in {
        "sqlite:///:memory:",
        "sqlite+pysqlite:///:memory:",
    }
