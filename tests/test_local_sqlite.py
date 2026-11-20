import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import api_routes
from app import database as database_module
from app.database import engine
from app import health as health_module
from app.db_models import Base, Question
from app.evaluation import service as evaluation_service
from app.main import app
from app.schemas import QuestionSet
from tests.test_evaluation_persistence import ANSWER, model_result
from tests.test_generation import valid_questions


@pytest.fixture
def isolated_sqlite(tmp_path, monkeypatch):
    database_path = tmp_path / "interview.db"
    url = f"sqlite:///{database_path.as_posix()}"
    test_engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
    )
    test_sessions = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(database_module, "DATABASE_URL", url)
    monkeypatch.setattr(database_module, "engine", test_engine)
    monkeypatch.setattr(database_module, "SessionLocal", test_sessions)
    monkeypatch.setattr(health_module, "DATABASE_URL", url)
    monkeypatch.setattr(health_module, "engine", test_engine)
    monkeypatch.setattr(
        health_module,
        "check_ollama",
        lambda: ("ok", "Ollama is reachable."),
    )
    yield test_engine, test_sessions
    test_engine.dispose()


def mock_question_generation(monkeypatch) -> None:
    generated = QuestionSet.model_validate(valid_questions())
    monkeypatch.setattr(api_routes, "generate_questions", lambda *_: generated)


def test_default_local_database_saves_questions_and_answers(monkeypatch) -> None:
    """Generate -> question IDs exist (so the answer box shows) -> evaluate -> saved."""
    generated = QuestionSet.model_validate(valid_questions())
    monkeypatch.setattr(api_routes, "generate_questions", lambda *_: generated)
    result = model_result()
    monkeypatch.setattr(
        evaluation_service,
        "call_evaluation",
        lambda prompt: (result, {"response": json.dumps(result.model_dump(mode="json"))}, 1),
    )

    with TestClient(app) as client:
        assert client.get("/api/health").json()["database"] == "ok"

        payload = client.post(
            "/api/generate", json={"input_type": "resume", "content": "Python developer"}
        ).json()
        assert payload["interview_id"]
        assert all(question["question_id"] for question in payload["questions"])

        report = client.post(
            "/api/evaluate-answer",
            json={
                "interview_id": payload["interview_id"],
                "question_id": payload["questions"][0]["question_id"],
                "answer": ANSWER,
            },
        )
        assert report.status_code == 200, report.text
        assert report.json()["final_score"] == 81.0
        interview_id = payload["interview_id"]

    # A new app start (new connections) still sees the saved rows.
    with TestClient(app) as client, engine.connect() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM questions WHERE interview_id = :id"),
            {"id": interview_id},
        ).scalar()
        assert count == 10
        stored = connection.execute(
            text("SELECT answer_text FROM answers WHERE interview_id = :id"),
            {"id": interview_id},
        ).scalar()
        assert stored == ANSWER
        assert client.get("/api/health").json()["database"] == "ok"


def test_generate_returns_safe_503_when_persistence_fails(
    isolated_sqlite, monkeypatch
) -> None:
    mock_question_generation(monkeypatch)
    monkeypatch.setattr(
        api_routes,
        "persist_generated_interview",
        Mock(
            side_effect=RuntimeError(
                "INSERT INTO questions failed at C:\\private\\db"
            )
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/generate",
            json={"input_type": "resume", "content": "Python developer"},
        )

    assert response.status_code == 503
    body = response.text
    assert response.json()["detail"] == api_routes.PERSISTENCE_ERROR_DETAIL
    assert "INSERT" not in body
    assert "RuntimeError" not in body
    assert "Traceback" not in body
    assert "private" not in body


def test_generate_without_configured_database_returns_null_ids(
    isolated_sqlite, monkeypatch
) -> None:
    mock_question_generation(monkeypatch)
    monkeypatch.setattr(database_module, "DATABASE_URL", "")
    monkeypatch.setattr(database_module, "engine", None)
    monkeypatch.setattr(database_module, "SessionLocal", None)
    monkeypatch.setattr(health_module, "DATABASE_URL", "")
    monkeypatch.setattr(health_module, "engine", None)

    with TestClient(app) as client:
        response = client.post(
            "/api/generate",
            json={"input_type": "resume", "content": "Python developer"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["interview_id"] is None
    assert all(question["question_id"] is None for question in payload["questions"])


def test_outdated_sqlite_schema_reports_mismatch_and_generate_returns_503(
    isolated_sqlite, monkeypatch
) -> None:
    test_engine, _ = isolated_sqlite
    mock_question_generation(monkeypatch)
    columns = [
        column.name
        for column in Question.__table__.columns
        if column.name != "position"
    ]
    column_sql = ", ".join(
        f'"{column}" TEXT'
        for column in columns
    )
    with test_engine.begin() as connection:
        connection.execute(text(f"CREATE TABLE questions ({column_sql})"))

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        response = client.post(
            "/api/generate",
            json={"input_type": "resume", "content": "Python developer"},
        )

    assert health["database"] == "schema_mismatch"
    assert "schema is outdated" in health["details"]["database"]
    assert response.status_code == 503
    assert response.json()["detail"] == api_routes.PERSISTENCE_ERROR_DETAIL


def test_fresh_sqlite_schema_persists_question_ids_and_reports_healthy(
    isolated_sqlite, monkeypatch
) -> None:
    mock_question_generation(monkeypatch)

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        response = client.post(
            "/api/generate",
            json={"input_type": "resume", "content": "Python developer"},
        )

    assert health["database"] == "ok"
    assert response.status_code == 200
    payload = response.json()
    assert payload["interview_id"]
    assert all(question["question_id"] for question in payload["questions"])


def test_health_checks_database_schema_on_every_request(isolated_sqlite) -> None:
    test_engine, _ = isolated_sqlite

    with TestClient(app) as client:
        first = client.get("/api/health").json()
        with test_engine.begin() as connection:
            connection.execute(text("DROP TABLE questions"))
        second = client.get("/api/health").json()

    assert first["database"] == "ok"
    assert second["database"] == "schema_mismatch"
