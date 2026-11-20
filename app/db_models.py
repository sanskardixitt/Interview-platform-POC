import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def uuid_text() -> str:
    return str(uuid.uuid4())


JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    pass


class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    candidate_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    questions: Mapped[list["Question"]] = relationship(back_populates="interview")
    answers: Mapped[list["Answer"]] = relationship(back_populates="interview")


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    interview_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("interviews.id"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(
        Integer, CheckConstraint("position >= 1 AND position <= 10"), nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    relevant_skill: Mapped[str] = mapped_column(Text, nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    expected_answer_topics: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    interview: Mapped["Interview"] = relationship(back_populates="questions")


class Answer(Base):
    __tablename__ = "answers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    interview_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("interviews.id"), index=True, nullable=False
    )
    question_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("questions.id"), index=True, nullable=False
    )
    candidate_id: Mapped[str] = mapped_column(String(128), nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    interview: Mapped["Interview"] = relationship(back_populates="answers")


class EvaluationRubric(Base):
    __tablename__ = "evaluation_rubrics"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_rubric_name_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class RubricDimension(Base):
    __tablename__ = "rubric_dimensions"
    __table_args__ = (UniqueConstraint("rubric_id", "key", name="uq_dimension_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    rubric_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_rubrics.id"), index=True, nullable=False
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)


class Evaluation(Base):
    __tablename__ = "evaluations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    answer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("answers.id"), index=True, nullable=False
    )
    rubric_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluation_rubrics.id"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    final_score: Mapped[float | None] = mapped_column(Numeric(5, 1), nullable=True)
    score_calculated_by: Mapped[str] = mapped_column(String(32), default="backend")
    requires_human_review: Mapped[bool] = mapped_column(default=False, nullable=False)
    review_reasons: Mapped[list[dict]] = mapped_column(JSON_TYPE, default=list)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scoring_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rubric_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ollama_options: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    answer_completeness: Mapped[str | None] = mapped_column(String(16), nullable=True)
    strengths: Mapped[list[str]] = mapped_column(JSON_TYPE, default=list)
    weaknesses: Mapped[list[str]] = mapped_column(JSON_TYPE, default=list)
    incorrect_claims: Mapped[list[str]] = mapped_column(JSON_TYPE, default=list)
    raw_model_output: Mapped[dict] = mapped_column(JSON_TYPE, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)


class EvaluationDimension(Base):
    __tablename__ = "evaluation_dimensions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    evaluation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluations.id"), index=True, nullable=False
    )
    dimension_key: Mapped[str] = mapped_column(String(64), nullable=False)
    suggested_score: Mapped[int] = mapped_column(
        SmallInteger,
        CheckConstraint("suggested_score >= 1 AND suggested_score <= 5"),
        nullable=False,
    )
    weight_applied: Mapped[int] = mapped_column(Integer, nullable=False)
    weighted_points: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    missing_points: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_verified: Mapped[bool] = mapped_column(default=False, nullable=False)


class EvaluationEvidence(Base):
    __tablename__ = "evaluation_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    evaluation_dimension_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evaluation_dimensions.id"),
        index=True,
        nullable=False,
    )
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    supports: Mapped[str] = mapped_column(Text, nullable=False)
    verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    match_type: Mapped[str] = mapped_column(String(16), nullable=False)
    start_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
