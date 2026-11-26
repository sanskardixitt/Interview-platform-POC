from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.config import ACTIVE_MODEL_NAME, EVAL_MAX_ANSWER_CHARS
from app.database import get_db
from app.db_models import (
    Answer,
    Evaluation,
    EvaluationDimension,
    EvaluationEvidence,
    EvaluationRubric,
    Interview,
    Question,
    RubricDimension,
)
from app.evaluation.schemas import EvaluationReport
from app.evaluation.service import evaluate
from app.evaluation.rubric import load_rubric
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)

router = APIRouter(prefix="/api")


class EvaluateAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interview_id: str
    question_id: str
    answer: str = Field(min_length=1, max_length=EVAL_MAX_ANSWER_CHARS)
    candidate_id: str | None = None

    @field_validator("answer")
    @classmethod
    def strip_and_validate_answer(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Answer must not be empty.")
        if len(value) > EVAL_MAX_ANSWER_CHARS:
            raise ValueError(
                f"Answer exceeds the configured maximum of {EVAL_MAX_ANSWER_CHARS} characters."
            )
        return value

    def cleaned_answer(self) -> str:
        return self.answer.strip()


def _utc_string(value: datetime | None) -> str:
    if value is None:
        value = datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _report(
    evaluation: Evaluation,
    answer: Answer,
    rubric: EvaluationRubric,
    db: Session,
) -> EvaluationReport:
    dimensions: list[dict] = []
    dimension_scores: dict[str, int] = {}
    evidence_by_dimension: dict[str, list[dict]] = {}
    for evidence in db.query(EvaluationEvidence).join(
        EvaluationDimension,
        EvaluationEvidence.evaluation_dimension_id == EvaluationDimension.id,
    ).filter(EvaluationDimension.evaluation_id == evaluation.id).all():
        evidence_by_dimension.setdefault(
            db.query(EvaluationDimension)
            .filter(EvaluationDimension.id == evidence.evaluation_dimension_id)
            .first()
            .dimension_key,
            [],
        ).append({
            "quote": evidence.quote,
            "supports": evidence.supports,
            "verified": evidence.verified,
            "match_type": evidence.match_type,
            "start_offset": evidence.start_offset,
            "end_offset": evidence.end_offset,
        })
    for dimension in db.query(EvaluationDimension).filter_by(
        evaluation_id=evaluation.id
    ).all():
        dimension_scores[dimension.dimension_key] = dimension.suggested_score
        dimensions.append({
            "key": dimension.dimension_key,
            "label": dimension.dimension_key.replace("_", " ").title(),
            "suggested_score": dimension.suggested_score,
            "weight": dimension.weight_applied,
            "weighted_points": float(dimension.weighted_points),
            "reason": dimension.reason,
            "confidence": dimension.confidence,
            "missing_points": dimension.missing_points,
            "evidence_verified": dimension.evidence_verified,
            "evidence": evidence_by_dimension.get(dimension.dimension_key, []),
        })
    return EvaluationReport(
        evaluation_id=evaluation.id,
        status=evaluation.status,
        interview_id=answer.interview_id,
        question_id=answer.question_id,
        rubric={
            "name": rubric.name,
            "version": rubric.version,
            "final_score": (
                float(evaluation.final_score)
                if evaluation.final_score is not None
                else None
            ),
            "max_score": 100,
            "score_calculated_by": evaluation.score_calculated_by,
            "dimension_scores": dimension_scores,
            "dimensions": dimensions,
        },
        final_score=float(evaluation.final_score) if evaluation.final_score is not None else None,
        max_score=100,
        score_calculated_by=evaluation.score_calculated_by,
        dimension_scores=dimension_scores,
        dimensions=dimensions,
        strengths=evaluation.strengths or [],
        weaknesses=evaluation.weaknesses or [],
        answer_completeness=evaluation.answer_completeness,
        incorrect_or_contradictory_claims=evaluation.incorrect_claims or [],
        requires_human_review=evaluation.requires_human_review,
        review_reasons=evaluation.review_reasons or [],
        model=evaluation.model_name,
        prompt_version=evaluation.prompt_version or "eval-v1",
        rubric_version=evaluation.rubric_version or rubric.version,
        scoring_version=evaluation.scoring_version or "weighted-v1",
        created_at=_utc_string(evaluation.created_at),
    )


@router.post("/evaluate-answer", response_model=EvaluationReport)
def evaluate_answer(
    request: EvaluateAnswerRequest,
    db: Session | None = Depends(get_db),
) -> EvaluationReport:
    if db is None:
        raise HTTPException(
            status_code=503,
            detail="Database is not configured. Configure DATABASE_URL and run Alembic migrations.",
        )
    answer_text = request.cleaned_answer()
    if not answer_text:
        raise HTTPException(status_code=422, detail="Answer must not be empty.")

    try:
        interview = db.query(Interview).filter_by(id=request.interview_id).first()
        question = db.query(Question).filter_by(
            id=request.question_id, interview_id=request.interview_id
        ).first()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc
    if not interview or not question:
        raise HTTPException(status_code=404, detail="Unknown interview or question.")

    rubric = db.query(EvaluationRubric).filter_by(is_active=True).first()
    if rubric is None:
        try:
            from app.evaluation.rubric import seed_rubric
            rubric = seed_rubric(db)
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Database unavailable.") from exc

    answer = Answer(
        interview_id=request.interview_id,
        question_id=request.question_id,
        candidate_id=request.candidate_id or interview.candidate_id or "demo-candidate",
        answer_text=answer_text,
    )
    db.add(answer)
    db.flush()
    evaluation = Evaluation(
        answer_id=answer.id,
        rubric_id=rubric.id,
        status="pending",
        score_calculated_by="backend",
        requires_human_review=False,
        review_reasons=[],
        ollama_options={
            "temperature": 0,
            "seed": 42,
            "num_ctx": 8192,
            "num_predict": 3072,
        },
        strengths=[],
        weaknesses=[],
        incorrect_claims=[],
        raw_model_output={},
        attempts=0,
    )
    db.add(evaluation)
    db.commit()

    try:
        rubric_config = load_rubric()
        rubric_dimensions = rubric_config["dimensions"]
        dimension_map = {
            dimension.key: dimension
            for dimension in db.query(RubricDimension)
            .filter_by(rubric_id=rubric.id)
            .all()
        }
        normalized_rubric = dict(rubric_config)
        normalized_rubric["dimensions"] = [
            {
                **dimension,
                "weight": dimension_map[dimension["key"]].weight,
                "label": dimension_map[dimension["key"]].label,
                "description": dimension["category_guidance"].get(
                    question.category, dimension["description"]
                ),
            }
            for dimension in rubric_dimensions
            if dimension["key"] in dimension_map
        ]
        question_data = {
            "question_id": question.id,
            "text": question.text,
            "question": question.text,
            "category": question.category,
            "difficulty": question.difficulty,
            "relevant_skill": question.relevant_skill,
            "expected_answer_topics": question.expected_answer_topics,
        }
        model_eval, evidence_rows, result = evaluate(
            question_data, normalized_rubric, answer_text
        )

        evidence_lookup: dict[str, list[dict]] = {}
        for assessment in model_eval.dimension_assessments:
            evidence_lookup[assessment.dimension] = [
                row for row in evidence_rows
                if row["dimension"] == assessment.dimension
            ]
        for assessment in model_eval.dimension_assessments:
            row = EvaluationDimension(
                evaluation_id=evaluation.id,
                dimension_key=assessment.dimension,
                suggested_score=assessment.suggested_score,
                weight_applied=normalized_rubric["dimensions"][
                    next(i for i, d in enumerate(normalized_rubric["dimensions"])
                         if d["key"] == assessment.dimension)
                ]["weight"],
                weighted_points=result["weighted_points"][assessment.dimension],
                reason=assessment.reason,
                missing_points=assessment.missing_points,
                confidence=assessment.confidence,
                evidence_verified=result["evidence_verified"][assessment.dimension],
            )
            db.add(row)
            db.flush()
            for evidence in evidence_lookup[assessment.dimension]:
                db.add(EvaluationEvidence(
                    evaluation_dimension_id=row.id,
                    quote=evidence["quote"],
                    supports=evidence["supports"],
                    verified=evidence["verified"],
                    match_type=evidence["match_type"],
                    start_offset=evidence["start_offset"],
                    end_offset=evidence["end_offset"],
                ))
        observations = model_eval.overall_observations
        evaluation.status = "completed"
        evaluation.final_score = result["final_score"]
        evaluation.requires_human_review = result["requires_human_review"]
        evaluation.review_reasons = result["review_reasons"]
        evaluation.model_name = ACTIVE_MODEL_NAME
        evaluation.prompt_version = "eval-v1"
        evaluation.scoring_version = "weighted-v1"
        evaluation.rubric_version = rubric.version
        evaluation.answer_completeness = observations.answer_completeness
        evaluation.strengths = observations.strengths
        evaluation.weaknesses = observations.weaknesses
        evaluation.incorrect_claims = observations.incorrect_or_contradictory_claims
        evaluation.raw_model_output = result["raw_model_output"]
        evaluation.attempts = result["attempts"]
        evaluation.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(evaluation)
        return _report(evaluation, answer, rubric, db)
    except (OllamaTimeoutError, OllamaConnectionError, OllamaRequestError, InvalidModelResponse) as exc:
        evaluation.status = "failed"
        evaluation.error_message = str(exc)
        evaluation.completed_at = datetime.now(timezone.utc)
        db.commit()
        status_code = 504 if isinstance(exc, OllamaTimeoutError) else 503 if isinstance(exc, OllamaConnectionError) else 502
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    except Exception as exc:
        evaluation.status = "failed"
        evaluation.error_message = "Evaluation could not be completed."
        evaluation.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=502, detail="Invalid model output after retries.") from exc


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationReport)
def get_evaluation(
    evaluation_id: str,
    db: Session | None = Depends(get_db),
) -> EvaluationReport:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    evaluation = db.query(Evaluation).filter_by(id=evaluation_id).first()
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found.")
    answer = db.query(Answer).filter_by(id=evaluation.answer_id).first()
    rubric = db.query(EvaluationRubric).filter_by(id=evaluation.rubric_id).first()
    if not answer or not rubric:
        raise HTTPException(status_code=404, detail="Evaluation not found.")
    return _report(evaluation, answer, rubric, db)


@router.get("/interviews/{interview_id}/evaluations")
def get_latest_evaluations(
    interview_id: str,
    db: Session | None = Depends(get_db),
) -> list[EvaluationReport]:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    interview = db.query(Interview).filter_by(id=interview_id).first()
    if not interview:
        raise HTTPException(status_code=404, detail="Unknown interview.")
    reports: list[EvaluationReport] = []
    questions = db.query(Question).filter_by(interview_id=interview_id).all()
    for question in questions:
        answer = db.query(Answer).filter_by(
            interview_id=interview_id, question_id=question.id
        ).order_by(Answer.created_at.desc()).first()
        if not answer:
            continue
        evaluation = db.query(Evaluation).filter_by(
            answer_id=answer.id
        ).order_by(Evaluation.created_at.desc()).first()
        if not evaluation:
            continue
        rubric = db.query(EvaluationRubric).filter_by(id=evaluation.rubric_id).first()
        if rubric:
            reports.append(_report(evaluation, answer, rubric, db))
    return reports
