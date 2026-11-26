"""HTTP API for JD-driven question sets (recruiter-facing).

    POST  /api/v2/documents/text                       .txt / .md / .pdf -> plain text
    POST  /api/v2/question-sets                        JD -> background job: sections + ~50 suggestions
    GET   /api/v2/question-sets                        recent sets
    GET   /api/v2/question-sets/{id}                   status, progress, sections, suggestions
    PATCH /api/v2/question-sets/{id}/suggestions/{sid} select / unselect / edit text
    POST  /api/v2/question-sets/{id}/approve           check selection rules -> background: signals
    POST  /api/v2/question-sets/{id}/reopen            back to review
    POST  /api/v2/question-sets/{id}/retry             resume a failed or stalled job
    POST  /api/v2/question-sets/{id}/match             rank approved questions against a resume
    POST  /api/v2/question-sets/{id}/interviews        create an interview from chosen questions
"""

from __future__ import annotations

import io
from pathlib import PurePath
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session, sessionmaker

from app.database import get_db
from app.db_models import QuestionSet, QuestionSuggestion
from app.followup import service as followup_service
from app.question_sets import service

router = APIRouter(prefix="/api/v2", tags=["question sets"])
MAX_DOC_BYTES = 3 * 1024 * 1024
MAX_JD_CHARS = 20_000


def _db(db: Session | None) -> Session:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    return db


def _factory(db: Session) -> sessionmaker:
    """Background jobs outlive the request's session: give them their own, on the same engine."""
    return sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False)


def _load(db: Session, set_id: str) -> QuestionSet:
    qs = db.get(QuestionSet, set_id)
    if qs is None:
        raise HTTPException(status_code=404, detail="Question set not found.")
    return qs


def _raise(exc: service.SetError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


# ---------------------------------------------------------------- documents


@router.post("/documents/text")
async def document_text(file: Annotated[UploadFile, File()]) -> dict:
    data = await file.read(MAX_DOC_BYTES + 1)
    if len(data) > MAX_DOC_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 3 MB.")
    suffix = PurePath(file.filename or "").suffix.lower()
    pages = None
    if suffix in {".txt", ".md", ".markdown", ""}:
        text = data.decode("utf-8", errors="replace")
    elif suffix == ".pdf":
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:30])
        except (PdfReadError, ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=f"Could not read this PDF: {exc}") from exc
    else:
        raise HTTPException(status_code=415, detail="Upload a .txt, .md or .pdf file (or paste the text).")
    text = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()
    if len(text) < 50:
        raise HTTPException(status_code=422, detail="Couldn't find enough text in this file (scanned PDF?). Paste it instead.")
    return {"filename": file.filename, "text": text[:MAX_JD_CHARS], "chars": len(text), "pages": pages,
            "truncated": len(text) > MAX_JD_CHARS}


# ---------------------------------------------------------------- sets


class CreateSetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jd_text: str = Field(min_length=200, max_length=MAX_JD_CHARS)
    title: str | None = Field(default=None, max_length=200)
    level: Literal["junior", "mid", "senior", "staff"] | None = None

    @field_validator("jd_text")
    @classmethod
    def strip(cls, value: str) -> str:
        if len(value.strip()) < 200:
            raise ValueError("The job description looks too short (need at least 200 characters).")
        return value.strip()


@router.post("/question-sets", status_code=202)
def create_set(body: CreateSetRequest, background: BackgroundTasks, db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = service.create_set(db, jd_text=body.jd_text, title=body.title, level=body.level)
    background.add_task(service.run_generation, _factory(db), qs.id)
    return service.set_view(qs)


@router.get("/question-sets")
def list_sets(limit: int = 25, db: Session | None = Depends(get_db)) -> list[dict]:
    return service.list_sets(_db(db), max(1, min(limit, 100)))


@router.get("/question-sets/{set_id}")
def get_set(set_id: str, db: Session | None = Depends(get_db)) -> dict:
    return service.set_view(_load(_db(db), set_id))


class UpdateSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected: bool | None = None
    text: str | None = Field(default=None, min_length=10, max_length=900)


@router.patch("/question-sets/{set_id}/suggestions/{suggestion_id}")
def update_suggestion(set_id: str, suggestion_id: str, body: UpdateSuggestion,
                      db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = _load(db, set_id)
    sug = db.get(QuestionSuggestion, suggestion_id)
    if sug is None or sug.set_id != qs.id:
        raise HTTPException(status_code=404, detail="Question not found in this set.")
    try:
        service.update_suggestion(db, qs, sug, selected=body.selected, text=body.text)
    except service.SetError as exc:
        raise _raise(exc) from exc
    db.refresh(qs)
    return {"suggestion": service.suggestion_view(sug), "selection": service.set_view(qs)["selection"],
            "sections": service.set_view(qs)["sections"]}


@router.post("/question-sets/{set_id}/approve", status_code=202)
def approve(set_id: str, background: BackgroundTasks, db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = _load(db, set_id)
    try:
        service.approve(db, qs)
    except service.SetError as exc:
        raise _raise(exc) from exc
    background.add_task(service.run_signals, _factory(db), qs.id)
    return service.set_view(qs)


@router.post("/question-sets/{set_id}/reopen")
def reopen(set_id: str, db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = _load(db, set_id)
    try:
        service.reopen(db, qs)
    except service.SetError as exc:
        raise _raise(exc) from exc
    return service.set_view(qs)


@router.post("/question-sets/{set_id}/retry", status_code=202)
def retry(set_id: str, background: BackgroundTasks, db: Session | None = Depends(get_db)) -> dict:
    """Continue a failed or stalled job from where it stopped (finished sections are kept)."""
    db = _db(db)
    qs = _load(db, set_id)
    if not (qs.status == "failed" or service.is_stalled(qs)):
        raise HTTPException(status_code=409, detail=f"Nothing to retry (status: {qs.status}).")
    signals_stage = (qs.progress or {}).get("phase") == "signals"
    qs.status = "preparing" if signals_stage else "generating"
    qs.error = None
    qs.updated_at = service._now()
    db.commit()
    background.add_task(service.run_signals if signals_stage else service.run_generation, _factory(db), qs.id)
    return service.set_view(qs)


class MatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_text: str = Field(min_length=50, max_length=20000)
    question_count: int = Field(default=5, ge=1, le=service.MAX_INTERVIEW_QUESTIONS)


@router.post("/question-sets/{set_id}/match")
def match(set_id: str, body: MatchRequest, db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = _load(db, set_id)
    try:
        row, recommended = service.match_resume(db, qs, body.resume_text.strip(), body.question_count)
    except service.SetError as exc:
        raise _raise(exc) from exc
    return service.match_view(row, recommended)


class InterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(min_length=1, max_length=128)
    suggestion_ids: list[str] = Field(min_length=1, max_length=service.MAX_INTERVIEW_QUESTIONS)
    match_id: str | None = Field(default=None, max_length=36)


@router.post("/question-sets/{set_id}/interviews", status_code=201)
def create_interview(set_id: str, body: InterviewRequest, db: Session | None = Depends(get_db)) -> dict:
    db = _db(db)
    qs = _load(db, set_id)
    try:
        session = service.create_interview(db, qs, candidate_id=body.candidate_id.strip(),
                                           suggestion_ids=body.suggestion_ids, match_id=body.match_id)
    except service.SetError as exc:
        raise _raise(exc) from exc
    return followup_service.session_view(session)
