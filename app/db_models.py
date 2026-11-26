import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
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


# --- Signal-driven follow-up interviews (v2) ---------------------------------


class FollowupSession(Base):
    """One text interview for a candidate against a job profile."""

    __tablename__ = "followup_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    blueprint: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    versions: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    items: Mapped[list["FollowupItem"]] = relationship(
        back_populates="session", order_by="FollowupItem.position"
    )
    llm_calls: Mapped[list["FollowupLLMCall"]] = relationship(
        back_populates="session", order_by="FollowupLLMCall.created_at"
    )


class FollowupItem(Base):
    """An asked question: an immutable snapshot of exactly what was asked."""

    __tablename__ = "followup_items"
    __table_args__ = (UniqueConstraint("session_id", "position", name="uq_followup_item_pos"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("followup_sessions.id"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    competency: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    ref: Mapped[str] = mapped_column(String(128), nullable=False)
    family_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    variant_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    claim_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    signals: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False)
    extend_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    max_followups: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    session: Mapped["FollowupSession"] = relationship(back_populates="items")
    turns: Mapped[list["FollowupTurn"]] = relationship(
        back_populates="item", order_by="FollowupTurn.turn_index"
    )
    signal_states: Mapped[list["FollowupSignalState"]] = relationship(back_populates="item")


class FollowupTurn(Base):
    """One interviewer prompt and the candidate's reply, with the decision behind it."""

    __tablename__ = "followup_turns"
    __table_args__ = (UniqueConstraint("item_id", "turn_index", name="uq_followup_turn_idx"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("followup_items.id"), index=True, nullable=False
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    target_signal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    template_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    phrasing_source: Mapped[str] = mapped_column(String(16), nullable=False)
    phrasing_rejected_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    observations: Mapped[list[dict]] = mapped_column(JSON_TYPE, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    answered_at: Mapped[datetime | None] = mapped_column(nullable=True)
    item: Mapped["FollowupItem"] = relationship(back_populates="turns")


class FollowupSignalState(Base):
    """Running evidence for one signal of one asked question."""

    __tablename__ = "followup_signal_states"
    __table_args__ = (UniqueConstraint("item_id", "signal_id", name="uq_followup_signal"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("followup_items.id"), index=True, nullable=False
    )
    signal_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="absent")
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    elicited: Mapped[str | None] = mapped_column(String(16), nullable=True)
    updated_turn_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    item: Mapped["FollowupItem"] = relationship(back_populates="signal_states")


class FollowupLLMCall(Base):
    """One model call made during an interview: what was sent, what came back,
    and what code decided about it. Recruiter-facing only; never sent to candidates."""

    __tablename__ = "followup_llm_calls"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("followup_sessions.id"), index=True, nullable=False
    )
    item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("followup_items.id"), nullable=True
    )
    turn_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("followup_turns.id"), index=True, nullable=True
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schema_name: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # False when the interview step this call belonged to was rolled back
    # (e.g. a later call failed and the candidate had to resubmit).
    step_saved: Mapped[bool] = mapped_column(default=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_limit_wait_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    request: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_json: Mapped[dict | list | None] = mapped_column(JSON_TYPE, nullable=True)
    attempt_log: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False)
    notes: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    session: Mapped["FollowupSession"] = relationship(back_populates="llm_calls")


class VoiceEvent(Base):
    """One speech-to-text or text-to-speech call: the voice cost ledger.

    STT rows also keep the raw transcript, so a reviewer can compare what the
    vendor heard with what the candidate finally submitted (``edit_ratio``).
    """

    __tablename__ = "voice_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("followup_sessions.id"), index=True, nullable=False
    )
    turn_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("followup_turns.id"), index=True, nullable=True
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)  # stt | tts
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)  # answer | question | intro | outro
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    voice: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | error
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Billable units: audio seconds for STT, characters for TTS.
    units: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cached: Mapped[bool] = mapped_column(default=False, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ttfb_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_file: Mapped[str | None] = mapped_column(String(128), nullable=True)
    used_for_answer: Mapped[bool] = mapped_column(default=False, nullable=False)
    edit_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


# --- JD-driven question sets --------------------------------------------------


class QuestionSet(Base):
    """Questions suggested from one job description, reviewed and selected by a recruiter.

    Lifecycle: generating -> review -> preparing -> ready (or failed at any step).
    """

    __tablename__ = "question_sets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    jd_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="generating")
    sections: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    progress: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    llm_log: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    versions: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    suggestions: Mapped[list["QuestionSuggestion"]] = relationship(
        back_populates="question_set", order_by="QuestionSuggestion.position"
    )


class QuestionSuggestion(Base):
    """One suggested question. Recruiter selection and edits are recorded on it."""

    __tablename__ = "question_suggestions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id"), index=True, nullable=False
    )
    section_id: Mapped[str] = mapped_column(String(64), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False)
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    jd_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    jd_quote_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    answer_points: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    tags: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    warnings: Mapped[list[str]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    selected: Mapped[bool] = mapped_column(default=False, nullable=False)
    signals: Mapped[list[dict] | None] = mapped_column(JSON_TYPE, nullable=True)
    extend: Mapped[str | None] = mapped_column(Text, nullable=True)
    signal_status: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    signal_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    question_set: Mapped["QuestionSet"] = relationship(back_populates="suggestions")


class ResumeMatch(Base):
    """How well each selected question fits one resume (kept so the interview
    plan can show, and later audit, why a question was chosen)."""

    __tablename__ = "resume_matches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_text)
    set_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("question_sets.id"), index=True, nullable=False
    )
    resume_text: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)  # llm | lexical
    results: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False)
    llm_log: Mapped[list[dict]] = mapped_column(JSON_TYPE, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
