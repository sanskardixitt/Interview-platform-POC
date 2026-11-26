"""Voice bookkeeping: cost ledger, session budget, transcript linking, spoken texts.

All functions here are synchronous DB work; async routes call them through a
thread pool so the event loop never blocks on the database.
"""

from __future__ import annotations

import difflib
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import ACTIVE_MODEL_NAME, LLM_USD_PER_M_INPUT, LLM_USD_PER_M_OUTPUT
from app.db_models import FollowupLLMCall, FollowupSession, VoiceEvent
from app.followup.bank import Signal
from app.voice.settings import (
    INR_PER_USD,
    KEYTERMS,
    SESSION_BUDGET_USD,
    STT_USD_PER_MIN,
    TTS_USD_PER_1K_CHARS,
)


class BudgetExceeded(Exception):
    pass


def stt_cost(provider: str, seconds: float) -> float:
    return round(STT_USD_PER_MIN.get(provider, 0) * seconds / 60, 8)


def tts_cost(provider: str, chars: int) -> float:
    return round(TTS_USD_PER_1K_CHARS.get(provider, 0) * chars / 1000, 8)


def llm_cost(prompt_tokens: int, completion_tokens: int) -> float:
    return round(prompt_tokens * LLM_USD_PER_M_INPUT / 1e6 + completion_tokens * LLM_USD_PER_M_OUTPUT / 1e6, 8)


def _llm_totals(db: Session, session_id: str) -> tuple[int, int, int]:
    row = db.execute(
        select(
            func.count(FollowupLLMCall.id),
            func.coalesce(func.sum(FollowupLLMCall.prompt_tokens), 0),
            func.coalesce(func.sum(FollowupLLMCall.completion_tokens), 0),
        ).where(FollowupLLMCall.session_id == session_id)
    ).one()
    return int(row[0]), int(row[1]), int(row[2])


def spent_usd(db: Session, session_id: str) -> float:
    voice = db.scalar(
        select(func.coalesce(func.sum(VoiceEvent.cost_usd), 0.0)).where(VoiceEvent.session_id == session_id)
    ) or 0.0
    _, prompt, completion = _llm_totals(db, session_id)
    return float(voice) + llm_cost(prompt, completion)


def ensure_budget(db: Session, session_id: str, estimate_usd: float) -> None:
    spent = spent_usd(db, session_id)
    if spent + estimate_usd > SESSION_BUDGET_USD:
        raise BudgetExceeded(
            f"This interview has used ${spent:.4f} of its ${SESSION_BUDGET_USD:.2f} vendor budget; "
            "the next call would exceed it. Raise VOICE_SESSION_BUDGET_USD or continue by typing."
        )


def safe_keyterms(signals: list[Signal]) -> list[str]:
    """STT boost words minus anything the current question scores on."""
    leaks = {t.strip().lower() for s in signals for t in s.leak_terms if t.strip()}
    return [k for k in KEYTERMS if not any(k.lower() in leak or leak in k.lower() for leak in leaks)]


def edit_ratio(transcript: str, submitted: str) -> float:
    """0 = submitted exactly as transcribed, 1 = completely rewritten."""
    if not transcript and not submitted:
        return 0.0
    return round(1 - difflib.SequenceMatcher(None, transcript.split(), submitted.split()).ratio(), 3)


def event_view(e: VoiceEvent) -> dict:
    from app.followup.service import iso

    audio_url = None
    if e.audio_file:
        folder = "audio" if e.kind == "tts" else "answers"
        audio_url = f"/api/v2/voice/{folder}/{e.audio_file}"
    return {
        "id": e.id, "turn_id": e.turn_id, "kind": e.kind, "purpose": e.purpose,
        "provider": e.provider, "model": e.model, "language": e.language, "voice": e.voice,
        "status": e.status, "error": e.error, "units": e.units, "cost_usd": e.cost_usd,
        "cached": e.cached, "latency_ms": e.latency_ms, "ttfb_ms": e.ttfb_ms, "text": e.text,
        "audio_url": audio_url, "used_for_answer": e.used_for_answer, "edit_ratio": e.edit_ratio,
        "request_id": e.request_id, "created_at": iso(e.created_at),
    }


def session_events(db: Session, session_id: str) -> list[dict]:
    rows = db.scalars(
        select(VoiceEvent).where(VoiceEvent.session_id == session_id).order_by(VoiceEvent.created_at)
    ).all()
    return [event_view(e) for e in rows]


def session_costs(db: Session, session: FollowupSession) -> dict:
    rows = db.scalars(select(VoiceEvent).where(VoiceEvent.session_id == session.id)).all()

    def bucket(kind: str) -> dict:
        by: dict[str, dict] = defaultdict(lambda: {"calls": 0, "units": 0.0, "usd": 0.0, "cached": 0, "errors": 0})
        for e in rows:
            if e.kind != kind:
                continue
            b = by[e.provider]
            b["calls"] += 1
            b["units"] += e.units if e.status == "ok" else 0
            b["usd"] += e.cost_usd
            b["cached"] += int(e.cached)
            b["errors"] += int(e.status != "ok")
        providers = [{"provider": p, **{k: round(v, 8) if isinstance(v, float) else v for k, v in b.items()}}
                     for p, b in by.items()]
        return {
            "calls": sum(p["calls"] for p in providers),
            "units": round(sum(p["units"] for p in providers), 2),
            "usd": round(sum(p["usd"] for p in providers), 8),
            "by_provider": providers,
        }

    calls, prompt, completion = _llm_totals(db, session.id)
    stt, tts = bucket("stt"), bucket("tts")
    llm = {
        "calls": calls, "prompt_tokens": prompt, "completion_tokens": completion,
        "usd": llm_cost(prompt, completion), "model": ACTIVE_MODEL_NAME,
        "usd_per_m_input": LLM_USD_PER_M_INPUT, "usd_per_m_output": LLM_USD_PER_M_OUTPUT,
    }
    total = round(stt["usd"] + tts["usd"] + llm["usd"], 8)
    return {
        "currency": "USD",
        "inr_per_usd": INR_PER_USD,
        "stt": {**stt, "unit": "seconds"},
        "tts": {**tts, "unit": "characters"},
        "llm": llm,
        "total_usd": total,
        "budget_usd": SESSION_BUDGET_USD,
        "remaining_usd": round(max(0.0, SESSION_BUDGET_USD - total), 8),
        "note": "List-price estimates before free credits, GST and volume discounts.",
    }


# ---------------------------------------------------------------- what the agent says


def intro_text(job_title: str, questions: int, minutes: int) -> str:
    return (
        f"Hi, thanks for joining. This is a voice interview for the {job_title} role. "
        f"There are {questions} questions, and it should take about {minutes} minutes. "
        "After each answer I may ask a follow-up about what you said. "
        "Take your time, think out loud, and tap the microphone when you are ready to answer. "
        "Let's begin."
    )


OUTRO_TEXT = (
    "That's the end of the interview. Thank you for your time. "
    "The hiring team will review your answers and get back to you."
)
