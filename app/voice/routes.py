"""HTTP API for the voice interview.

Candidate-facing (scoped to one interview, never reveals signals):
    POST /api/v2/exam/{id}/speech       speak the current prompt / intro / outro (TTS)
    POST /api/v2/exam/{id}/transcribe   one recorded answer -> transcript (STT)
    GET  /api/v2/voice/audio/{file}     synthesized prompt audio
    GET  /api/v2/voice/config           vendors, defaults, limits (no keys)

Recruiter-facing:
    GET  /api/v2/voice/sessions/{id}/costs    STT + TTS + LLM spend vs budget
    GET  /api/v2/voice/sessions/{id}/events   every STT/TTS call, with raw transcripts
    GET  /api/v2/voice/answers/{file}         recorded answer audio

The TTS endpoint never takes free text: it speaks only server-chosen text (the
prompt waiting for an answer, or the fixed intro/outro), so it cannot be used as
an open text-to-speech proxy that burns vendor credit.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app import observability
from app import config
from app.database import get_db
from app.db_models import FollowupSession, FollowupTurn, VoiceEvent
from app.followup import service
from app.followup.bank import get_bank
from app.voice import compare as stt_compare
from app.voice import ledger
from app.voice.audio import AudioFormatError, peak_level, wav_duration
from app.voice.providers import STT_PROVIDERS, TTS_PROVIDERS, synthesize, transcribe
from app.voice.settings import (
    ANSWER_AUDIO_DIR,
    DEFAULT_STT,
    DEFAULT_TTS,
    MAX_ANSWER_SECONDS,
    MAX_TRANSCRIBES_PER_TURN,
    MAX_UPLOAD_BYTES,
    MIN_ANSWER_SECONDS,
    SESSION_BUDGET_USD,
    STORE_ANSWER_AUDIO,
    STT_USD_PER_MIN,
    TTS_CACHE_DIR,
    TTS_USD_PER_1K_CHARS,
)

router = APIRouter(prefix="/api/v2", tags=["voice interview"])
logger = logging.getLogger(__name__)
_TTS_FILE = re.compile(r"^[a-f0-9]{64}\.(mp3|wav)$")
_ANSWER_FILE = re.compile(r"^[a-f0-9]{32}\.wav$")
SILENCE_PEAK = 0.01


def _require_db(db: Session | None) -> Session:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured.")
    return db


def _first_enabled(registry: dict, preferred: str) -> str | None:
    if preferred in registry and registry[preferred].enabled():
        return preferred
    return next((pid for pid, p in registry.items() if p.enabled()), None)


@router.get("/voice/config")
def voice_config() -> dict:
    def row(p, price: float, unit: str) -> dict:
        return {"id": p.id, "vendor": p.vendor, "label": p.label, "model": p.model, "note": p.note,
                "enabled": p.enabled(), "price_usd": round(price, 6), "price_unit": unit}

    return {
        "inspector_enabled": config.INSPECTOR_ENABLED,
        "stt": [row(p, STT_USD_PER_MIN.get(p.id, 0), "per minute") for p in STT_PROVIDERS.values()],
        "tts": [row(p, TTS_USD_PER_1K_CHARS.get(p.id, 0), "per 1K chars") for p in TTS_PROVIDERS.values()],
        "defaults": {
            "stt": _first_enabled(STT_PROVIDERS, DEFAULT_STT),
            "tts": _first_enabled(TTS_PROVIDERS, DEFAULT_TTS),
            "voice": "female",
            "language": "en-IN",
        },
        "limits": {
            "min_answer_seconds": MIN_ANSWER_SECONDS,
            "max_answer_seconds": MAX_ANSWER_SECONDS,
            "max_transcribes_per_turn": MAX_TRANSCRIBES_PER_TURN,
            "session_budget_usd": SESSION_BUDGET_USD,
        },
        "stores_answer_audio": STORE_ANSWER_AUDIO,
    }


# ---------------------------------------------------------------- TTS


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    what: Literal["current", "intro", "outro"] = "current"
    provider: str
    voice: Literal["female", "male"] = "female"


def _speech_text(db: Session, session_id: str, what: str) -> tuple[str, str | None]:
    """The only texts the agent may speak, and the turn they belong to."""
    session = db.get(FollowupSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="This interview link is not valid.")
    if what == "outro":
        return ledger.OUTRO_TEXT, None
    if what == "intro":
        view = service.candidate_view(session, get_bank())
        return ledger.intro_text(view["job_title"], view["total_questions"],
                                 view["suggested_total_minutes"]), None
    try:
        _, _, turn = service.waiting_turn(db, session_id)
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return turn.prompt_text, turn.id


def _cached_file(key: str) -> Path | None:
    for ext in ("mp3", "wav"):
        path = TTS_CACHE_DIR / f"{key}.{ext}"
        if path.exists():
            return path
    return None


def _save_event(db: Session, **fields) -> VoiceEvent:
    event = VoiceEvent(request_id=observability.current_request_id(), **fields)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.post("/exam/{session_id}/speech")
async def speech(session_id: str, body: SpeechRequest, db: Session | None = Depends(get_db)) -> dict:
    db = _require_db(db)
    provider = TTS_PROVIDERS.get(body.provider)
    if provider is None:
        raise HTTPException(status_code=422, detail=f"Unknown TTS provider '{body.provider}'.")
    if not provider.enabled():
        raise HTTPException(status_code=422, detail=f"{provider.label} has no API key configured.")

    text, turn_id = await run_in_threadpool(_speech_text, db, session_id, body.what)
    key = hashlib.sha256(f"{provider.id}|{body.voice}|{text}".encode()).hexdigest()
    common = dict(session_id=session_id, turn_id=turn_id, kind="tts", purpose=body.what if body.what != "current" else "question",
                  provider=provider.id, model=provider.model, language="en-IN", voice=body.voice,
                  units=len(text), text=text)

    cached = _cached_file(key)
    if cached is not None:
        observability.record("TTS cache hit", "logic", meta={"file": cached.name, "cost_usd": 0})
        event = await run_in_threadpool(lambda: _save_event(
            db, **common, status="ok", cost_usd=0.0, cached=True, latency_ms=0, audio_file=cached.name))
        return {**_speech_view(event), "ttfb_ms": 0, "total_ms": 0}

    estimate = ledger.tts_cost(provider.id, len(text))
    try:
        await run_in_threadpool(ledger.ensure_budget, db, session_id, estimate)
    except ledger.BudgetExceeded as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc

    result = await synthesize(provider, text, body.voice)
    if result.audio is None:
        await run_in_threadpool(lambda: _save_event(
            db, **common, status="error", error=result.error, cost_usd=0.0, latency_ms=result.total_ms))
        raise HTTPException(status_code=502, detail=f"{provider.label} could not speak this: {result.error}")

    name = f"{key}.{result.audio.ext}"
    TTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = TTS_CACHE_DIR / f".{uuid.uuid4().hex}.tmp"
    tmp.write_bytes(result.audio.data)
    os.replace(tmp, TTS_CACHE_DIR / name)  # atomic: a reader never sees half a file
    event = await run_in_threadpool(lambda: _save_event(
        db, **common, status="ok", cost_usd=estimate, latency_ms=result.total_ms,
        ttfb_ms=result.audio.ttfb_ms, audio_file=name))
    return {**_speech_view(event), "ttfb_ms": result.audio.ttfb_ms, "total_ms": result.total_ms}


def _speech_view(e: VoiceEvent) -> dict:
    return {
        "event_id": e.id, "text": e.text, "audio_url": f"/api/v2/voice/audio/{e.audio_file}",
        "provider": e.provider, "model": e.model, "voice": e.voice, "chars": int(e.units),
        "cached": e.cached, "cost_usd": e.cost_usd,
    }


@router.get("/voice/audio/{name}", include_in_schema=False)
def tts_audio(name: str) -> FileResponse:
    if not _TTS_FILE.match(name) or not (TTS_CACHE_DIR / name).is_file():
        raise HTTPException(status_code=404)
    media = "audio/mpeg" if name.endswith(".mp3") else "audio/wav"
    return FileResponse(TTS_CACHE_DIR / name, media_type=media,
                        headers={"Cache-Control": "private, max-age=86400, immutable"})


# ---------------------------------------------------------------- STT


def _prepare_stt(db: Session, session_id: str) -> tuple[str, list, int]:
    try:
        _, item, turn = service.waiting_turn(db, session_id)
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    attempts = db.query(VoiceEvent).filter(
        VoiceEvent.turn_id == turn.id, VoiceEvent.kind == "stt", VoiceEvent.purpose == "answer"
    ).count()
    if attempts >= MAX_TRANSCRIBES_PER_TURN:
        raise HTTPException(
            status_code=429,
            detail=f"You've recorded this answer {attempts} times. Please type any corrections instead.",
        )
    return turn.id, service.item_signals(item), attempts


@router.post("/exam/{session_id}/transcribe")
async def transcribe_answer(
    session_id: str,
    request: Request,
    audio: Annotated[UploadFile, File(description="16 kHz mono 16-bit WAV")],
    provider: Annotated[str, Form()],
    language: Annotated[Literal["en-IN", "hinglish"], Form()] = "en-IN",
    db: Session | None = Depends(get_db),
) -> dict:
    db = _require_db(db)
    declared = int(request.headers.get("content-length") or 0)
    if declared > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Recording is longer than {MAX_ANSWER_SECONDS} s.")
    stt = STT_PROVIDERS.get(provider)
    if stt is None:
        raise HTTPException(status_code=422, detail=f"Unknown STT provider '{provider}'.")
    if not stt.enabled():
        raise HTTPException(status_code=422, detail=f"{stt.label} has no API key configured.")

    turn_id, signals, attempts = await run_in_threadpool(_prepare_stt, db, session_id)

    wav = await audio.read(MAX_UPLOAD_BYTES + 1)
    if len(wav) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Recording is longer than {MAX_ANSWER_SECONDS} s.")
    with observability.span("Validate audio", "logic") as sp:
        try:
            duration = wav_duration(wav)
        except AudioFormatError as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
        if duration < MIN_ANSWER_SECONDS:
            raise HTTPException(status_code=422, detail="That recording is too short. Please answer again.")
        if duration > MAX_ANSWER_SECONDS + 1:
            raise HTTPException(status_code=413, detail=f"Recording is longer than {MAX_ANSWER_SECONDS} s.")
        peak = peak_level(wav)
        sp.meta = {"duration_s": round(duration, 2), "bytes": len(wav), "peak_level": round(peak, 3)}
        if peak < SILENCE_PEAK:
            # Don't pay a vendor to transcribe silence.
            raise HTTPException(status_code=422, detail="We couldn't hear anything. Check your microphone and try again.")

    estimate = ledger.stt_cost(stt.id, duration)
    try:
        await run_in_threadpool(ledger.ensure_budget, db, session_id, estimate)
    except ledger.BudgetExceeded as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc

    keyterms = ledger.safe_keyterms(signals)
    observability.record("Choose STT boost words", "logic",
                         meta={"sent": keyterms, "rule": "generic vocabulary minus this question's leak terms"})
    result = await transcribe(stt, wav, duration, language, keyterms)

    audio_file = None
    if STORE_ANSWER_AUDIO and result.error is None:
        ANSWER_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        audio_file = f"{uuid.uuid4().hex}.wav"
        (ANSWER_AUDIO_DIR / audio_file).write_bytes(wav)

    event = await run_in_threadpool(lambda: _save_event(
        db, session_id=session_id, turn_id=turn_id, kind="stt", purpose="answer", provider=stt.id,
        model=stt.model, language=language, status="ok" if result.error is None else "error",
        error=result.error, units=round(duration, 2),
        cost_usd=estimate if result.error is None else 0.0, latency_ms=result.latency_ms,
        text=result.text if result.error is None else None, audio_file=audio_file))
    if result.error is not None:
        raise HTTPException(status_code=502, detail=f"{stt.label} failed: {result.error}")
    return {
        "transcript_id": event.id, "text": result.text, "provider": stt.id, "model": stt.model,
        "language": language, "duration_s": round(duration, 2), "latency_ms": result.latency_ms,
        "cost_usd": estimate, "attempts_left": max(0, MAX_TRANSCRIBES_PER_TURN - attempts - 1),
        "audio_stored": audio_file is not None,
    }


@router.get("/voice/answers/{name}", include_in_schema=False)
def answer_audio(name: str) -> FileResponse:
    if not _ANSWER_FILE.match(name) or not (ANSWER_AUDIO_DIR / name).is_file():
        raise HTTPException(status_code=404)
    return FileResponse(ANSWER_AUDIO_DIR / name, media_type="audio/wav",
                        headers={"Cache-Control": "private, no-store"})


# ---------------------------------------------------------------- recruiter


@router.get("/voice/sessions/{session_id}/costs")
def costs(session_id: str, db: Session | None = Depends(get_db)) -> dict:
    db = _require_db(db)
    session = db.get(FollowupSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return ledger.session_costs(db, session)


@router.get("/voice/sessions/{session_id}/events")
def events(session_id: str, db: Session | None = Depends(get_db)) -> list[dict]:
    db = _require_db(db)
    if db.get(FollowupSession, session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return ledger.session_events(db, session_id)


# ---------------------------------------------------------------- answer linking (used by the exam route)


def check_transcript(db: Session, session_id: str, transcript_id: str) -> VoiceEvent:
    """A spoken answer must reference a successful transcript of the turn now waiting."""
    event = db.get(VoiceEvent, transcript_id)
    try:
        _, _, turn = service.waiting_turn(db, session_id)
    except service.SessionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    if (event is None or event.session_id != session_id or event.kind != "stt"
            or event.status != "ok" or event.turn_id != turn.id):
        raise HTTPException(status_code=422, detail="That transcript does not belong to this question.")
    return event


def link_transcript(db: Session, event_id: str, answer: str) -> float:
    event = db.get(VoiceEvent, event_id)
    ratio = ledger.edit_ratio(event.text or "", answer)
    event.used_for_answer = True
    event.edit_ratio = ratio
    db.commit()
    return ratio


# ---------------------------------------------------------------- vendor comparison (POC / recruiter)


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # What was actually said, typed by the tester. Optional; enables word error rate.
    reference: str | None = Field(default=None, max_length=5000)
    providers: list[str] | None = None


def _load_for_compare(db: Session, event_id: str) -> tuple[VoiceEvent, bytes, list]:
    event = db.get(VoiceEvent, event_id)
    if event is None or event.kind != "stt" or event.status != "ok":
        raise HTTPException(status_code=404, detail="No transcribed answer with that id.")
    if not event.audio_file or not (ANSWER_AUDIO_DIR / event.audio_file).is_file():
        raise HTTPException(
            status_code=409,
            detail="This answer's audio was not kept (VOICE_STORE_ANSWER_AUDIO=false), so it can't be re-transcribed.",
        )
    turn = db.get(FollowupTurn, event.turn_id) if event.turn_id else None
    signals = service.item_signals(turn.item) if turn else []
    return event, (ANSWER_AUDIO_DIR / event.audio_file).read_bytes(), signals


@router.post("/voice/events/{event_id}/compare")
async def compare_vendors(event_id: str, body: CompareRequest, db: Session | None = Depends(get_db)) -> dict:
    """Send the same recorded answer to every other enabled STT vendor, in parallel.

    Each result is stored as an STT event (purpose "compare") for the same turn, so its
    cost shows in the ledger and, while the question is still open, the candidate can
    submit any of the transcripts. Gated by the inspector flag: it is a POC tool.
    """
    if not config.INSPECTOR_ENABLED:
        raise HTTPException(status_code=404, detail="Vendor comparison is a POC tool (set INSPECTOR_ENABLED=true).")
    db = _require_db(db)
    original, wav, signals = await run_in_threadpool(_load_for_compare, db, event_id)
    duration = wav_duration(wav)
    chosen = [
        p for pid, p in STT_PROVIDERS.items()
        if p.enabled() and pid != original.provider and (not body.providers or pid in body.providers)
    ]
    if not chosen:
        raise HTTPException(status_code=422, detail="No other speech-to-text vendor is configured.")
    estimate = sum(ledger.stt_cost(p.id, duration) for p in chosen)
    try:
        await run_in_threadpool(ledger.ensure_budget, db, original.session_id, estimate)
    except ledger.BudgetExceeded as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc

    language = original.language or "en-IN"
    keyterms = ledger.safe_keyterms(signals)
    outcomes = await asyncio.gather(*(transcribe(p, wav, duration, language, keyterms) for p in chosen))

    def save() -> list[VoiceEvent]:
        rows = []
        for p, r in zip(chosen, outcomes):
            rows.append(_save_event(
                db, session_id=original.session_id, turn_id=original.turn_id, kind="stt", purpose="compare",
                provider=p.id, model=p.model, language=language, status="ok" if r.error is None else "error",
                error=r.error, units=round(duration, 2), cost_usd=ledger.stt_cost(p.id, duration) if r.error is None else 0.0,
                latency_ms=r.latency_ms, text=r.text if r.error is None else None, audio_file=original.audio_file,
            ))
        return rows

    saved = await run_in_threadpool(save)

    def row(event: VoiceEvent, is_original: bool) -> dict:
        p = STT_PROVIDERS.get(event.provider)
        return {
            "event_id": event.id, "provider": event.provider, "label": p.label if p else event.provider,
            "vendor": p.vendor if p else "", "model": event.model, "is_original": is_original,
            "status": event.status, "error": event.error, "text": event.text or "",
            "latency_ms": event.latency_ms, "cost_usd": event.cost_usd,
            "words": len(stt_compare.words(event.text or "")),
        }

    rows = [row(original, True)] + [row(e, False) for e in saved]
    ok = [r for r in rows if r["status"] == "ok"]
    for r, score in zip(ok, stt_compare.agreement([r["text"] for r in ok])):
        r["agreement"] = score
    reference = (body.reference or "").strip()
    for r in rows:
        r.setdefault("agreement", None)
        r["wer"] = stt_compare.wer(reference, r["text"]) if reference and r["status"] == "ok" else None
    observability.record("Compare STT vendors", "logic", meta={
        "original": original.provider, "vendors": [p.id for p in chosen], "duration_s": round(duration, 2),
        "reference_given": bool(reference), "cost_usd": round(estimate, 6),
    })
    return {
        "source_event_id": original.id, "turn_id": original.turn_id, "duration_s": round(duration, 2),
        "language": language, "keyterms": keyterms, "reference": reference or None,
        "results": rows, "new_cost_usd": round(sum(r["cost_usd"] for r in rows if not r["is_original"]), 8),
    }
