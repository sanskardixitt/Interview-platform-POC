import logging

from sqlalchemy.orm import Session

from app.db_models import Interview, Question

logger = logging.getLogger(__name__)


def persist_generated_interview(
    db: Session | None,
    candidate_id: str,
    question_set,
) -> tuple[str | None, list[str | None]]:
    if db is None:
        logger.warning("Skipping question persistence because DATABASE_URL is not configured.")
        return None, [None] * len(question_set.questions)
    try:
        interview = Interview(candidate_id=candidate_id)
        db.add(interview)
        db.flush()
        question_ids: list[str | None] = []
        for position, question in enumerate(question_set.questions, start=1):
            row = Question(
                interview_id=interview.id,
                position=position,
                text=question.question,
                category=question.category.value,
                difficulty=question.difficulty.value,
                relevant_skill=question.relevant_skill,
                reasoning=question.reasoning,
                expected_answer_topics=question.expected_answer_topics,
            )
            db.add(row)
            db.flush()
            question_ids.append(row.id)
        db.commit()
        return interview.id, question_ids
    except Exception:
        db.rollback()
        raise
