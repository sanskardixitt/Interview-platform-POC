import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)
from app.question_generator import generate_questions
from app.schemas import GenerationRequest, QuestionSet
from app.database import get_db
from app.repositories import persist_generated_interview

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
PERSISTENCE_ERROR_DETAIL = (
    "Questions were generated but could not be saved to the database. Check the "
    "server logs; if you use a local SQLite file from an older version, delete "
    "data/interview_poc.db and restart."
)


@router.post("/generate", response_model=QuestionSet)
def generate(
    request: GenerationRequest,
    db: Session | None = Depends(get_db),
) -> QuestionSet:
    try:
        question_set = generate_questions(request.input_type, request.content)
        try:
            interview_id, question_ids = persist_generated_interview(
                db,
                request.candidate_id,
                question_set,
            )
        except Exception as exc:
            logger.exception("Could not save generated questions")
            raise HTTPException(
                status_code=503,
                detail=PERSISTENCE_ERROR_DETAIL,
            ) from exc
        if interview_id:
            question_set.interview_id = interview_id
            for question, question_id in zip(question_set.questions, question_ids):
                question.question_id = question_id
        return question_set
    except OllamaTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except OllamaConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OllamaRequestError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except InvalidModelResponse as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
