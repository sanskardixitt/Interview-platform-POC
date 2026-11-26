"""Interview session orchestration.

Each candidate answer is processed as one atomic step:

    save answer -> detect signals -> verify quotes -> merge state
      -> policy decides -> phrase follow-up (or move on) -> commit

If any model call fails, the transaction is rolled back and nothing is saved,
so the client can safely resubmit the same answer.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import ACTIVE_MODEL_NAME, EVAL_MAX_ANSWER_CHARS, LLM_PROVIDER
from app.db_models import (
    FollowupItem,
    FollowupLLMCall,
    FollowupSession,
    FollowupSignalState,
    FollowupTurn,
)
from app.followup import detector, phraser, planner
from app.followup.bank import QuestionBank, Signal, get_bank
from app.followup.detector import DETECTOR_PROMPT_VERSION
from app.followup.generation import GENERATION_PROMPT_VERSION
from app.followup.llm import LLMTrace, capture_llm_calls
from app.followup.phraser import PHRASER_PROMPT_VERSION
from app.followup.policy import POLICY_VERSION, AskedFollowUp, SignalState, decide, merge_observation

logger = logging.getLogger(__name__)
IdFor = str | None | Callable[[LLMTrace], str | None]


class SessionError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class StepResult:
    session: FollowupSession
    answered_item: FollowupItem
    answered_turn: FollowupTurn
    decision_action: str
    decision_reason: str
    next_turn: FollowupTurn | None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    """ISO-8601 in UTC with an explicit offset.

    SQLite hands back naive datetimes; without the offset a browser would parse
    them as local time and every timer would be off by the UTC offset.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _signals(item: FollowupItem) -> list[Signal]:
    return [Signal.model_validate(raw) for raw in item.signals]


# ------------------------------------------------------------------ model call log


def _store_traces(
    db: Session,
    traces: list[LLMTrace],
    *,
    session_id: str,
    item_id: IdFor = None,
    turn_id: IdFor = None,
    step_saved: bool = True,
) -> None:
    """Persist captured model calls. ``item_id``/``turn_id`` = a value or a function of the trace."""

    def pick(value: IdFor, trace: LLMTrace) -> str | None:
        return value(trace) if callable(value) else value

    for t in traces:
        db.add(FollowupLLMCall(
            session_id=session_id,
            item_id=pick(item_id, t),
            turn_id=pick(turn_id, t),
            purpose=t.purpose,
            prompt_version=t.prompt_version,
            schema_name=t.schema_name,
            provider=t.provider,
            model=t.model,
            status=t.status,
            step_saved=step_saved,
            attempts=len(t.attempt_log) or 1,
            latency_ms=t.latency_ms,
            rate_limit_wait_ms=t.rate_limit_wait_ms,
            prompt_tokens=t.prompt_tokens,
            completion_tokens=t.completion_tokens,
            finish_reason=t.finish_reason,
            request=t.request,
            prompt=t.prompt,
            response_text=t.response_text,
            response_json=t.response_json,
            attempt_log=t.attempt_log,
            notes=list(t.notes),
            error=t.error,
            created_at=t.started_at,
        ))


def _store_failed_step(
    db: Session, traces: list[LLMTrace], session_id: str, item_id: str, turn_id: str
) -> None:
    """After a rollback, keep the call log anyway: it explains why the step failed."""
    if not traces:
        return
    try:
        _store_traces(db, traces, session_id=session_id, item_id=item_id, turn_id=turn_id, step_saved=False)
        db.commit()
    except Exception:  # never let logging hide the original error
        db.rollback()
        logger.exception("Could not store the model call log for a failed step")


def llm_call_summary(call: FollowupLLMCall) -> dict:
    return {
        "id": call.id,
        "purpose": call.purpose,
        "status": call.status,
        "provider": call.provider,
        "model": call.model,
        "latency_ms": call.latency_ms,
        "rate_limit_wait_ms": call.rate_limit_wait_ms,
        "prompt_tokens": call.prompt_tokens,
        "completion_tokens": call.completion_tokens,
        "attempts": call.attempts,
        "step_saved": call.step_saved,
        "notes": call.notes or [],
        "created_at": iso(call.created_at),
    }


def llm_call_detail(call: FollowupLLMCall) -> dict:
    return {
        **llm_call_summary(call),
        "session_id": call.session_id,
        "item_id": call.item_id,
        "turn_id": call.turn_id,
        "prompt_version": call.prompt_version,
        "schema_name": call.schema_name,
        "finish_reason": call.finish_reason,
        "request": call.request,
        "prompt": call.prompt,
        "response_text": call.response_text,
        "response_json": call.response_json,
        "attempt_log": call.attempt_log or [],
        "error": call.error,
    }


# ------------------------------------------------------------------ start


def _usage(db: Session, candidate_id: str) -> tuple[dict, dict, set]:
    family_rows = db.execute(
        select(FollowupItem.family_id, func.count())
        .where(FollowupItem.family_id.is_not(None))
        .group_by(FollowupItem.family_id)
    ).all()
    variant_rows = db.execute(
        select(FollowupItem.family_id, FollowupItem.variant_id, func.count())
        .where(FollowupItem.family_id.is_not(None))
        .group_by(FollowupItem.family_id, FollowupItem.variant_id)
    ).all()
    seen_rows = db.execute(
        select(FollowupItem.family_id)
        .join(FollowupSession, FollowupSession.id == FollowupItem.session_id)
        .where(FollowupSession.candidate_id == candidate_id, FollowupItem.family_id.is_not(None))
    ).all()
    return (
        {family: count for family, count in family_rows},
        {f"{family}/{variant}": count for family, variant, count in variant_rows},
        {row[0] for row in seen_rows},
    )


def start_session(
    db: Session,
    bank: QuestionBank,
    *,
    job_id: str,
    candidate_id: str,
    resume_text: str | None,
) -> FollowupSession:
    job = bank.jobs.get(job_id)
    if job is None:
        raise SessionError(404, f"Unknown job_id '{job_id}'.")
    usage, variant_usage, seen = _usage(db, candidate_id)
    with capture_llm_calls() as traces:
        blueprint = planner.plan_interview(
            bank, job,
            jd_text=job.jd_text(),
            resume_text=resume_text,
            usage=usage,
            variant_usage=variant_usage,
            seen_by_candidate=seen,
        )
    if not blueprint.items:
        raise SessionError(409, "No eligible questions for this candidate: " + " ".join(blueprint.notes))

    session = FollowupSession(
        job_id=job.job_id,
        candidate_id=candidate_id,
        status="active",
        blueprint=blueprint.as_dict(),
        versions={
            "bank_library": bank.library_version,
            "planner": planner.PLANNER_VERSION,
            "policy": POLICY_VERSION,
            "detector_prompt": DETECTOR_PROMPT_VERSION,
            "phraser_prompt": PHRASER_PROMPT_VERSION,
            "generation_prompt": GENERATION_PROMPT_VERSION,
            "llm_provider": LLM_PROVIDER,
            "model": ACTIVE_MODEL_NAME,
        },
    )
    db.add(session)
    db.flush()
    created = add_planned_items(db, session, blueprint.items, job.max_followups_per_question)
    resume_item_id = next((i.id for i in created if i.source == "resume_template"), None)
    # A resume probe that produced a question belongs to that question; one
    # that failed (and fell back to the bank) stays on the session's plan.
    _store_traces(
        db, traces, session_id=session.id,
        item_id=lambda t: resume_item_id if t.purpose == "resume_probe" else None,
    )
    db.commit()
    db.refresh(session)
    return session


def add_planned_items(
    db: Session, session: FollowupSession, planned_items: list, max_followups: int
) -> list[FollowupItem]:
    """Snapshot planned questions into the session; the first one becomes active."""
    created: list[FollowupItem] = []
    for position, planned in enumerate(planned_items, start=1):
        item = FollowupItem(
            session_id=session.id,
            position=position,
            competency=planned.competency,
            source=planned.source,
            ref=planned.ref,
            family_id=planned.family_id,
            variant_id=planned.variant_id,
            question_text=planned.question_text,
            claim_quote=planned.claim_quote,
            signals=[s.model_dump() for s in planned.signals],
            extend_prompt=planned.extend,
            max_followups=max_followups,
            status="active" if position == 1 else "pending",
        )
        db.add(item)
        db.flush()
        for signal in planned.signals:
            db.add(FollowupSignalState(item_id=item.id, signal_id=signal.id, kind=signal.kind))
        if position == 1:
            db.add(_main_turn(item))
        created.append(item)
    return created


def _main_turn(item: FollowupItem) -> FollowupTurn:
    return FollowupTurn(
        item_id=item.id,
        turn_index=0,
        kind="main",
        prompt_text=item.question_text,
        template_text=item.question_text,
        phrasing_source="verbatim",
        decision_reason="Main question for this competency, asked verbatim.",
    )


# ------------------------------------------------------------------ answer


def _load_active(db: Session, session_id: str) -> tuple[FollowupSession, FollowupItem, FollowupTurn]:
    session = db.get(FollowupSession, session_id)
    if session is None:
        raise SessionError(404, "Session not found.")
    if session.status != "active":
        raise SessionError(409, "This interview is already complete.")
    item = next((i for i in session.items if i.status == "active"), None)
    turn = next((t for t in item.turns if t.answer_text is None), None) if item else None
    if item is None or turn is None:
        raise SessionError(409, "No question is waiting for an answer.")
    return session, item, turn


def waiting_turn(db: Session, session_id: str) -> tuple[FollowupSession, FollowupItem, FollowupTurn]:
    """The active session, question and the turn waiting for an answer (SessionError otherwise)."""
    return _load_active(db, session_id)


def item_signals(item: FollowupItem) -> list[Signal]:
    return _signals(item)


def submit_answer(db: Session, session_id: str, answer: str) -> StepResult:
    session, item, turn = _load_active(db, session_id)
    # Plain ids survive a rollback (ORM objects expire), for the failed-step log.
    ids = (session.id, item.id, turn.id)
    with capture_llm_calls() as traces:
        try:
            return _process_answer(db, session, item, turn, answer, traces, ids)
        except Exception:
            db.rollback()
            _store_failed_step(db, traces, *ids)
            raise


def _process_answer(
    db: Session,
    session: FollowupSession,
    item: FollowupItem,
    turn: FollowupTurn,
    answer: str,
    traces: list[LLMTrace],
    ids: tuple[str, str, str],
) -> StepResult:
    turn.answer_text = answer
    turn.answered_at = _now()

    signals = _signals(item)
    transcript = []
    for t in item.turns:
        transcript.append(("interviewer", t.prompt_text))
        if t.answer_text:
            transcript.append(("candidate", t.answer_text))

    observations = detector.detect_signals(item.question_text, signals, transcript)
    turn.observations = [o.as_dict() for o in observations]

    states = {s.signal_id: s for s in item.signal_states}
    targeted_so_far = {t.target_signal_id for t in item.turns if t.target_signal_id}
    for obs in observations:
        row = states[obs.signal_id]
        merged = merge_observation(
            SignalState(row.status, row.quote, row.elicited),
            obs.status,
            obs.quote,
            already_targeted=obs.signal_id in targeted_so_far,
        )
        if merged.status != row.status:
            row.status, row.quote, row.elicited = merged.status, merged.quote, merged.elicited
            row.updated_turn_index = turn.turn_index

    asked = [AskedFollowUp(t.kind, t.target_signal_id) for t in item.turns if t.kind != "main"]
    decision = decide(
        signals,
        {sid: SignalState(r.status, r.quote, r.elicited) for sid, r in states.items()},
        asked,
        max_followups=item.max_followups,
        extend_prompt=item.extend_prompt,
    )

    next_turn: FollowupTurn | None = None
    phrased_turn: FollowupTurn | None = None
    if decision.action != "end":
        target = next((s for s in signals if s.id == decision.signal_id), None)
        phrasing = phraser.phrase_followup(
            action=decision.action,
            template=decision.template or "",
            signal=target,
            last_answer=answer,
            main_question=item.question_text,
        )
        next_turn = phrased_turn = FollowupTurn(
            item_id=item.id,
            turn_index=turn.turn_index + 1,
            kind=decision.action,
            target_signal_id=decision.signal_id,
            prompt_text=phrasing.text,
            template_text=decision.template,
            phrasing_source=phrasing.source,
            phrasing_rejected_reason=phrasing.rejected_reason,
            decision_reason=decision.reason,
        )
        db.add(next_turn)
    else:
        item.status = "done"
        following = next((i for i in session.items if i.status == "pending"), None)
        if following is not None:
            following.status = "active"
            next_turn = _main_turn(following)
            db.add(next_turn)
        else:
            session.status = "completed"
            session.completed_at = _now()

    db.flush()  # assigns the new turn's id, and surfaces a duplicate submit here
    # Detection read the answer to THIS turn; phrasing wrote the NEXT turn's prompt.
    session_id, item_id, answered_turn_id = ids
    _store_traces(
        db, traces, session_id=session_id, item_id=item_id,
        turn_id=lambda t: phrased_turn.id if (t.purpose == "phrase_followup" and phrased_turn) else answered_turn_id,
    )
    db.commit()
    if next_turn is not None:
        db.refresh(next_turn)
    return StepResult(session, item, turn, decision.action, decision.reason, next_turn)


# ------------------------------------------------------------------ view


def _competency_label(bank: QuestionBank, competency: str) -> str:
    found = bank.competencies.get(competency)
    return found.label if found else competency.replace("_", " ")


def session_view(session: FollowupSession, bank: QuestionBank | None = None) -> dict:
    bank = bank or get_bank()
    job = bank.jobs.get(session.job_id)

    # Model calls: summaries only (the full prompt and output load on demand).
    calls = list(session.llm_calls)
    calls_by_turn: dict[str, list[dict]] = {}
    calls_by_item: dict[str, list[dict]] = {}
    planning_calls: list[dict] = []
    for call in calls:
        summary = llm_call_summary(call)
        if call.turn_id:
            calls_by_turn.setdefault(call.turn_id, []).append(summary)
        elif call.item_id:
            calls_by_item.setdefault(call.item_id, []).append(summary)
        else:
            planning_calls.append(summary)

    planned = {i + 1: p for i, p in enumerate((session.blueprint or {}).get("items", []))}
    items = []
    for item in session.items:
        kinds = {s["id"]: s["kind"] for s in item.signals}
        items.append({
            "item_id": item.id,
            "position": item.position,
            "competency": item.competency,
            "competency_label": planned.get(item.position, {}).get("section_label")
            or _competency_label(bank, item.competency),
            "source": item.source,
            "ref": item.ref,
            "claim_quote": item.claim_quote,
            "status": item.status,
            "question": item.question_text,
            "signals": [
                {
                    "id": s.signal_id, "kind": kinds.get(s.signal_id, s.kind),
                    "status": s.status, "quote": s.quote, "elicited": s.elicited,
                }
                for s in sorted(item.signal_states, key=lambda r: list(kinds).index(r.signal_id))
            ],
            "turns": [
                {
                    "turn_id": t.id, "turn_index": t.turn_index, "kind": t.kind,
                    "target_signal_id": t.target_signal_id, "prompt": t.prompt_text,
                    "phrasing_source": t.phrasing_source,
                    "phrasing_rejected_reason": t.phrasing_rejected_reason,
                    "decision_reason": t.decision_reason, "answer": t.answer_text,
                    "template_text": t.template_text,
                    "observations": t.observations or [],
                    "llm_calls": calls_by_turn.get(t.id, []),
                    "created_at": iso(t.created_at), "answered_at": iso(t.answered_at),
                }
                for t in item.turns
            ],
            "llm_calls": calls_by_item.get(item.id, []),
        })
    current = None
    if session.status == "active":
        for item in session.items:
            if item.status == "active":
                waiting = next((t for t in item.turns if t.answer_text is None), None)
                if waiting:
                    current = {
                        "item_id": item.id, "position": item.position,
                        "kind": waiting.kind, "prompt": waiting.prompt_text,
                    }
    return {
        "session_id": session.id,
        "job_id": session.job_id,
        "job_title": job.title if job else (session.blueprint or {}).get("job_title", session.job_id),
        "candidate_id": session.candidate_id,
        "status": session.status,
        "versions": session.versions,
        "blueprint": session.blueprint,
        "current": current,
        "items": items,
        "llm_calls": planning_calls,
        "llm_usage": {
            "calls": len(calls),
            "failed": sum(c.status != "ok" for c in calls),
            "prompt_tokens": sum(c.prompt_tokens or 0 for c in calls),
            "completion_tokens": sum(c.completion_tokens or 0 for c in calls),
            "latency_ms": sum(c.latency_ms for c in calls),
            "rate_limit_wait_ms": sum(c.rate_limit_wait_ms for c in calls),
        },
        "created_at": iso(session.created_at),
        "completed_at": iso(session.completed_at),
        "server_time": iso(_now()),
    }


# ------------------------------------------------------------------ candidate view

# What a candidate may see. Signals, quotes, decision reasons, follow-up types
# (probe vs challenge) and bank refs are deliberately absent: any of them would
# tell the candidate what the evaluator is looking for.


def candidate_view(session: FollowupSession, bank: QuestionBank) -> dict:
    job = bank.jobs.get(session.job_id)
    planned = {i + 1: item for i, item in enumerate(session.blueprint.get("items", []))}

    current = None
    if session.status == "active":
        item = next((i for i in session.items if i.status == "active"), None)
        waiting = next((t for t in item.turns if t.answer_text is None), None) if item else None
        if item and waiting:
            current = {
                "position": item.position,
                "topic": planned.get(item.position, {}).get("section_label")
                or _competency_label(bank, item.competency),
                "kind": "question" if waiting.kind == "main" else "follow_up",
                "turn_index": waiting.turn_index,
                "prompt": waiting.prompt_text,
                "question_started_at": iso(item.turns[0].created_at),
                "suggested_minutes": planned.get(item.position, {}).get("minutes"),
                "thread": [
                    {
                        "kind": "question" if t.kind == "main" else "follow_up",
                        "prompt": t.prompt_text,
                        "answer": t.answer_text,
                    }
                    for t in item.turns if t.answer_text is not None
                ],
            }
    return {
        "session_id": session.id,
        "status": session.status,
        "job_title": job.title if job else (session.blueprint or {}).get("job_title", session.job_id),
        "total_questions": len(session.items),
        "completed_questions": sum(i.status == "done" for i in session.items),
        "suggested_total_minutes": sum(int(i.get("minutes") or 0) for i in planned.values()),
        "max_answer_chars": EVAL_MAX_ANSWER_CHARS,
        "current": current,
        "completed_at": iso(session.completed_at),
        "server_time": iso(_now()),
    }


def list_sessions(db: Session, limit: int = 25) -> list[dict]:
    rows = db.scalars(
        select(FollowupSession).order_by(FollowupSession.created_at.desc()).limit(limit)
    ).all()
    bank = get_bank()

    def title(s: FollowupSession) -> str:
        job = bank.jobs.get(s.job_id)
        return job.title if job else (s.blueprint or {}).get("job_title", s.job_id)

    return [
        {
            "session_id": s.id,
            "candidate_id": s.candidate_id,
            "job_id": s.job_id,
            "job_title": title(s),
            "source": "question_set" if s.job_id.startswith("qs:") else "role_profile",
            "status": s.status,
            "total_questions": len(s.items),
            "completed_questions": sum(i.status == "done" for i in s.items),
            "created_at": iso(s.created_at),
            "completed_at": iso(s.completed_at),
        }
        for s in rows
    ]
