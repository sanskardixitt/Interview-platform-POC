import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.db_models import (
    Answer,
    Base,
    Evaluation,
    EvaluationDimension,
    EvaluationEvidence,
    Interview,
    Question,
)
from app.evaluation import service as evaluation_service
from app.evaluation.rubric import seed_rubric
from app.evaluation.schemas import ModelEvaluation
from app.main import app


ANSWER = (
    "I created an index on user_id because it matches the most common lookup; "
    "it uses extra storage and slows writes."
)


def model_result() -> ModelEvaluation:
    weights_and_scores = [
        ("conceptual_understanding", 4),
        ("technical_accuracy", 5),
        ("practical_application", 3),
        ("communication", 4),
    ]
    return ModelEvaluation.model_validate({
        "dimension_assessments": [
            {
                "dimension": key,
                "evidence": [{
                    "quote": "I created an index on user_id",
                    "supports": "The answer explains a concrete indexing choice.",
                }],
                "missing_points": [],
                "reason": "The response provides relevant evidence.",
                "suggested_score": score,
                "confidence": "high",
            }
            for key, score in weights_and_scores
        ],
        "overall_observations": {
            "strengths": ["Identifies a common lookup."],
            "weaknesses": [],
            "incorrect_or_contradictory_claims": [],
            "answer_completeness": "Good",
        },
    })


@pytest.fixture
def db_client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with test_session() as db:
        interview = Interview(candidate_id="demo-candidate")
        db.add(interview)
        db.flush()
        question = Question(
            interview_id=interview.id,
            position=1,
            text="How would you design a database index?",
            category="Technical",
            difficulty="Medium",
            relevant_skill="Database indexing",
            reasoning="Tests trade-off understanding.",
            expected_answer_topics=["Index trade-offs", "Query plans"],
        )
        db.add(question)
        seed_rubric(db)
        db.commit()
        interview_id, question_id = interview.id, question.id

    try:
        with TestClient(app) as client:
            yield client, test_session, interview_id, question_id
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_evaluate_answer_persists_report_and_append_only_history(
    db_client, monkeypatch
) -> None:
    # This mocked test verifies the persistence and scoring pipeline, not model judgment quality.
    result = model_result()
    monkeypatch.setattr(
        evaluation_service,
        "call_evaluation",
        lambda prompt: (
            result,
            {"response": json.dumps(result.model_dump(mode="json"))},
            1,
        ),
    )
    client, test_session, interview_id, question_id = db_client
    request = {
        "interview_id": interview_id,
        "question_id": question_id,
        "answer": f"  {ANSWER}  ",
    }

    first = client.post("/api/evaluate-answer", json=request)
    assert first.status_code == 200, first.text
    report = first.json()
    assert report["status"] == "completed"
    assert report["final_score"] == 81.0
    assert report["rubric"]["final_score"] == 81.0
    assert report["score_calculated_by"] == "backend"
    assert len(report["dimensions"]) == 4
    assert report["dimensions"][0]["evidence"][0]["verified"] is True

    with test_session() as db:
        answers = db.query(Answer).order_by(Answer.created_at).all()
        evaluations = db.query(Evaluation).all()
        dimensions = db.query(EvaluationDimension).all()
        evidence = db.query(EvaluationEvidence).all()
        assert answers[0].answer_text == ANSWER
        assert len(answers) == 1
        assert len(evaluations) == 1
        assert len(dimensions) == 4
        assert len(evidence) == 4
        assert evaluations[0].raw_model_output["response"]

    second = client.post("/api/evaluate-answer", json=request)
    assert second.status_code == 200, second.text
    assert second.json()["evaluation_id"] != report["evaluation_id"]
    with test_session() as db:
        assert db.query(Answer).count() == 2
        assert db.query(Evaluation).count() == 2

    retrieved = client.get(f"/api/evaluations/{report['evaluation_id']}")
    assert retrieved.status_code == 200
    assert retrieved.json()["final_score"] == 81.0

    latest = client.get(f"/api/interviews/{interview_id}/evaluations")
    assert latest.status_code == 200
    assert len(latest.json()) == 1
    assert latest.json()[0]["evaluation_id"] == second.json()["evaluation_id"]
