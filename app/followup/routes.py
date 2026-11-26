"""HTTP API for signal-driven follow-up interviews (v2). Additive to v1."""

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import observability
from app.config import EVAL_MAX_ANSWER_CHARS
from app.database import get_db
from app.db_models import FollowupLLMCall, FollowupSession
from app.followup import service
from app.followup.bank import get_bank
from app.followup.generation import DraftBrief, GenerationRejected, draft_bank_question, generate_resume_probe
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)

router = APIRouter(prefix="/api/v2", tags=["follow-up interviews (v2)"])
logger = logging.getLogger(__name__)
SAMPLE_DIR = Path(__file__).resolve().parents[2] / "sample_data"


class StartSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = "senior-backend-fintech"
    candidate_id: str = Field(min_length=1, max_length=128)
    resume_text: str | None = Field(default=None, max_length=20000)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=EVAL_MAX_ANSWER_CHARS)

    @field_validator("answer")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Answer must not be empty.")
        return value


class ExamAnswerRequest(AnswerRequest):
    # Set when the answer was spoken: the transcript it was built from. The
    # server records how much the candidate edited it before submitting.
    transcript_id: str | None = Field(default=None, max_length=36)


class ResumeProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_text: str = Field(min_length=20, max_length=20000)
    template_id: str = "metric-improvement"


def _require_db(db: Session | None) -> Session:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    return db


def _model_error(exc: Exception) -> HTTPException:
    if isinstance(exc, OllamaTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, OllamaConnectionError):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


MODEL_ERRORS = (InvalidModelResponse, OllamaConnectionError, OllamaRequestError, OllamaTimeoutError)


def _trace_decision(step: service.StepResult) -> None:
    """Show the inspector what code decided after the model read the answer."""
    observability.record(
        "Policy decision (code, not the model)",
        "logic",
        meta={
            "action": step.decision_action,
            "reason": step.decision_reason,
            "next_turn_kind": step.next_turn.kind if step.next_turn else None,
            "next_target_signal": step.next_turn.target_signal_id if step.next_turn else None,
            "phrasing_source": step.next_turn.phrasing_source if step.next_turn else None,
        },
        response={"observations": step.answered_turn.observations},
    )


@router.get("/bank")
def bank_summary() -> dict:
    bank = get_bank()
    return {
        "library_version": bank.library_version,
        "competencies": [c.model_dump() for c in bank.competencies.values()],
        "jobs": [j.model_dump() for j in bank.jobs.values()],
        "questions": [
            {
                "ref": q.ref, "family_id": q.family_id, "competency": q.competency, "status": q.status,
                "retired_reason": q.retired_reason, "level": q.level, "difficulty": q.difficulty,
                "minutes": q.minutes, "tags": q.tags,
                "variants": [v.variant_id for v in q.variants],
                "prompts": [{"variant_id": v.variant_id, "label": v.label, "prompt": v.prompt} for v in q.variants],
                "signals": [{"id": s.id, "kind": s.kind, "description": s.description} for s in q.signals],
                "extend": q.extend,
            }
            for q in bank.questions.values()
        ],
        "resume_templates": [
            {"template_id": t.template_id, "competency": t.competency,
             "signals": [{"id": s.id, "kind": s.kind} for s in t.signals]}
            for t in bank.resume_templates.values()
        ],
    }


@router.get("/samples")
def samples() -> dict:
    def read(name: str) -> str:
        path = SAMPLE_DIR / name
        return path.read_text(encoding="utf-8") if path.exists() else ""

    return {
        "candidate_id": "aman-verma-sample",
        "job_id": "senior-backend-fintech",
        "resume_text": read("resume_aman.md"),
        "jd_text": read("jd_senior_backend_fintech.md"),
    }


@router.post("/sessions", status_code=201)
def create_session(request: StartSessionRequest, db: Session | None = Depends(get_db)) -> dict:
    db = _require_db(db)
    try:
        session = service.start_session(
            db, get_bank(),
            job_id=request.job_id,
            candidate_id=request.candidate_id,
            resume_text=request.resume_text,
        )
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except MODEL_ERRORS as exc:
        raise _model_error(exc) from exc
    return service.session_view(session)


@router.get("/sessions/{session_id}")
def get_session(session_id: str, db: Session | None = Depends(get_db)) -> dict:
    db = _require_db(db)
    session = db.get(FollowupSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return service.session_view(session)


@router.post("/sessions/{session_id}/answers")
def submit_answer(
    session_id: str, request: AnswerRequest, db: Session | None = Depends(get_db)
) -> dict:
    db = _require_db(db)
    try:
        step = service.submit_answer(db, session_id, request.answer)
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409, detail="This answer was already submitted. Reload the session."
        ) from exc
    except MODEL_ERRORS as exc:
        raise _model_error(exc) from exc
    _trace_decision(step)
    db.refresh(step.session)
    return {
        "step": {
            "answered_item_position": step.answered_item.position,
            "answered_turn_kind": step.answered_turn.kind,
            "observations": step.answered_turn.observations,
            "decision": {"action": step.decision_action, "reason": step.decision_reason},
            "next_kind": step.next_turn.kind if step.next_turn else None,
        },
        "session": service.session_view(step.session),
    }


@router.get("/llm-calls/{call_id}")
def llm_call(call_id: str, db: Session | None = Depends(get_db)) -> dict:
    """Full record of one model call: prompt, raw output, parsed JSON, attempts.

    Recruiter-facing (it reveals signals and the evaluation prompt); the
    candidate exam API never links to it.
    """
    db = _require_db(db)
    call = db.get(FollowupLLMCall, call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="Model call not found.")
    return service.llm_call_detail(call)


@router.get("/sessions")
def recent_sessions(limit: int = 25, db: Session | None = Depends(get_db)) -> list[dict]:
    db = _require_db(db)
    return service.list_sessions(db, limit=max(1, min(limit, 100)))


# ---------------------------------------------------------------- candidate exam
# The candidate UI uses only these two endpoints. They never return signals,
# quotes, decision reasons or follow-up types. (POC: the session id is the only
# credential; real deployments need candidate auth and expiring links.)


@router.get("/exam/{session_id}", tags=["candidate exam"])
def exam_state(session_id: str, db: Session | None = Depends(get_db)) -> dict:
    db = _require_db(db)
    session = db.get(FollowupSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="This interview link is not valid.")
    return service.candidate_view(session, get_bank())


@router.post("/exam/{session_id}/answers", tags=["candidate exam"])
def exam_answer(
    session_id: str, request: ExamAnswerRequest, db: Session | None = Depends(get_db)
) -> dict:
    from app.voice.routes import check_transcript, link_transcript

    db = _require_db(db)
    transcript = check_transcript(db, session_id, request.transcript_id) if request.transcript_id else None
    transcript_id = transcript.id if transcript else None
    try:
        step = service.submit_answer(db, session_id, request.answer)
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409, detail="This answer was already submitted."
        ) from exc
    except MODEL_ERRORS as exc:
        logger.warning("Model error during exam answer: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="We couldn't process your answer just now. Nothing was lost; please submit again.",
        ) from exc
    _trace_decision(step)
    if transcript_id:
        ratio = link_transcript(db, transcript_id, request.answer)
        observability.record("Link spoken transcript", "logic",
                             meta={"transcript_id": transcript_id, "edit_ratio": ratio})
    db.refresh(step.session)
    return service.candidate_view(step.session, get_bank())


@router.post("/resume-probes")
def preview_resume_probe(request: ResumeProbeRequest) -> dict:
    template = get_bank().resume_templates.get(request.template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Unknown resume template.")
    try:
        probe = generate_resume_probe(request.resume_text, template)
    except GenerationRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MODEL_ERRORS as exc:
        raise _model_error(exc) from exc
    return {
        "template": f"{probe.template_id}@v{probe.template_version}",
        "claim_quote": probe.claim_quote,
        "question": probe.question,
        "signals": [{"id": s.id, "kind": s.kind} for s in probe.signals],
    }


@router.post("/bank/drafts")
def create_bank_draft(brief: DraftBrief) -> dict:
    try:
        result = draft_bank_question(brief, get_bank())
    except GenerationRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MODEL_ERRORS as exc:
        raise _model_error(exc) from exc
    return {
        "status": "draft",
        "automated_checks_passed": result.automated_checks_passed,
        "checks": result.checks,
        "suggested_path": f"question_bank/questions/{result.family.family_id}.json",
        "family": result.family.model_dump(),
    }
