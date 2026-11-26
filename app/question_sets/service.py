"""Question-set workflow: JD -> 50 suggestions -> recruiter selection -> signals -> interviews.

Long LLM work (generation, signals) runs as a background job with its own DB
session and writes progress after every step, so the UI can poll and a crash
leaves a resumable state (``retry`` continues where it stopped).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import ACTIVE_MODEL_NAME, LLM_PROVIDER
from app.db_models import FollowupSession, QuestionSet, QuestionSuggestion, ResumeMatch
from app.followup import service as followup_service
from app.followup.bank import Signal
from app.followup.detector import DETECTOR_PROMPT_VERSION
from app.followup.llm import LLMTrace, capture_llm_calls
from app.followup.phraser import PHRASER_PROMPT_VERSION
from app.followup.planner import PlannedItem
from app.followup.policy import POLICY_VERSION
from app.question_sets import generator, matcher
from app.question_sets.generator import SET_PROMPT_VERSION, SectionPlan

logger = logging.getLogger(__name__)
MIN_SELECTED = int(os.getenv("QUESTION_SET_MIN_SELECTED", "20"))
MAX_INTERVIEW_QUESTIONS = 12
MAX_FOLLOWUPS = 3
SIGNAL_BATCH = 4
STALE_AFTER = timedelta(minutes=15)
SessionFactory = Callable[[], Session]


class SetError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _log_entry(t: LLMTrace) -> dict:
    return {
        "purpose": t.purpose, "status": t.status, "latency_ms": t.latency_ms,
        "prompt_tokens": t.prompt_tokens, "completion_tokens": t.completion_tokens,
        "rate_limit_wait_ms": t.rate_limit_wait_ms, "notes": list(t.notes), "error": t.error,
        "model": t.model, "at": followup_service.iso(t.started_at),
    }


class _Job:
    """Shared plumbing for background steps: progress, call log, failure handling."""

    def __init__(self, db: Session, qs: QuestionSet, traces: list[LLMTrace]):
        self.db, self.qs, self.traces, self.logged = db, qs, traces, 0

    def save(self, **progress) -> None:
        if progress:
            self.qs.progress = {**(self.qs.progress or {}), **progress}
        new = self.traces[self.logged:]
        if new:
            self.qs.llm_log = [*(self.qs.llm_log or []), *(_log_entry(t) for t in new)]
            self.logged = len(self.traces)
        self.qs.updated_at = _now()
        self.db.commit()


# ================================================================ create + generate


def create_set(db: Session, *, jd_text: str, title: str | None, level: str | None) -> QuestionSet:
    qs = QuestionSet(
        title=(title or "").strip() or "Untitled role",
        level=level or "senior",
        jd_text=jd_text.strip(),
        status="generating",
        sections=[],
        # user_title/user_level: the recruiter named them, so the model must not overwrite them.
        progress={"step": "analyzing", "message": "Reading the job description", "done": 0, "total": 0,
                  "user_title": bool((title or "").strip()), "user_level": bool(level)},
        llm_log=[],
        versions={"set_prompt": SET_PROMPT_VERSION, "llm_provider": LLM_PROVIDER, "model": ACTIVE_MODEL_NAME},
    )
    db.add(qs)
    db.commit()
    db.refresh(qs)
    return qs


def run_generation(factory: SessionFactory, set_id: str) -> None:
    with factory() as db, capture_llm_calls() as traces:
        qs = db.get(QuestionSet, set_id)
        if qs is None:
            return
        job = _Job(db, qs, traces)
        try:
            job.save(phase="generation")
            if not qs.sections:
                analysis = generator.analyze_jd(qs.jd_text, qs.level if qs.progress.get("user_level") else None)
                qs.sections = [s.as_dict() for s in analysis.sections]
                if not qs.progress.get("user_title"):
                    qs.title = analysis.role_title
                qs.level = analysis.level
                job.save(step="sections", message="Planned the sections", total=len(qs.sections))

            existing = [s.text for s in qs.suggestions]
            position = len(qs.suggestions)
            for index, raw in enumerate(qs.sections):
                section = SectionPlan(**raw)
                have = sum(1 for s in qs.suggestions if s.section_id == section.id)
                if have >= section.target:
                    continue
                job.save(step="questions", done=index, total=len(qs.sections),
                         message=f"Writing questions for {section.label}")
                section.target -= have
                for suggestion in generator.generate_section(qs.jd_text, qs.title, qs.level, section, existing):
                    position += 1
                    existing.append(suggestion.text)
                    db.add(QuestionSuggestion(
                        set_id=qs.id, section_id=section.id, position=position,
                        text=suggestion.text, original_text=suggestion.text, kind=suggestion.kind,
                        difficulty=suggestion.difficulty, minutes=suggestion.minutes,
                        jd_quote=suggestion.jd_quote or None, jd_quote_verified=suggestion.jd_quote_verified,
                        answer_points=suggestion.answer_points, tags=suggestion.tags, warnings=suggestion.warnings,
                    ))
                job.save(done=index + 1)
                db.refresh(qs)
            qs.status = "review"
            qs.error = None
            job.save(step="done", done=len(qs.sections), message=f"{len(qs.suggestions)} questions ready for review")
        except Exception as exc:  # noqa: BLE001 - any failure becomes a visible, retryable state
            logger.exception("Question set generation failed")
            db.rollback()
            qs = db.get(QuestionSet, set_id)
            job.qs = qs
            qs.status = "failed"
            qs.error = f"Generation stopped: {exc}"[:1000]
            job.save(step="failed", message="Generation stopped; press Retry to continue where it left off")


# ================================================================ review + approve


def section_counts(qs: QuestionSet) -> dict[str, dict]:
    counts = {s["id"]: {"total": 0, "selected": 0} for s in qs.sections}
    for s in qs.suggestions:
        bucket = counts.setdefault(s.section_id, {"total": 0, "selected": 0})
        bucket["total"] += 1
        bucket["selected"] += int(s.selected)
    return counts


def selection_problems(qs: QuestionSet) -> list[str]:
    counts = section_counts(qs)
    selected = sum(c["selected"] for c in counts.values())
    problems = []
    if selected < MIN_SELECTED:
        problems.append(f"Select at least {MIN_SELECTED} questions ({selected} selected).")
    labels = {s["id"]: s["label"] for s in qs.sections}
    empty = [labels.get(sid, sid) for sid, c in counts.items() if c["total"] and not c["selected"]]
    if empty:
        problems.append("Pick at least one question from every section: " + ", ".join(empty) + ".")
    return problems


def update_suggestion(db: Session, qs: QuestionSet, sug: QuestionSuggestion,
                      *, selected: bool | None, text: str | None) -> QuestionSuggestion:
    if qs.status != "review":
        raise SetError(409, "Selection is locked. Reopen the set for review to change it.")
    if text is not None:
        clean = " ".join(text.split())
        problems = generator.suggestion_problems(clean, max_words=80)
        blocking = [p for p in problems if p.startswith("mentions protected") or p == "empty"]
        if blocking:
            raise SetError(422, "; ".join(blocking))
        sug.text = clean
        sug.warnings = list(problems) + (
            ["JD quote not found in the JD"] if sug.jd_quote and not sug.jd_quote_verified else []
        )
        sug.signals, sug.extend, sug.signal_status = None, None, "none"  # text changed: signals are stale
    if selected is not None:
        sug.selected = selected
    qs.updated_at = _now()
    db.commit()
    return sug


def approve(db: Session, qs: QuestionSet) -> None:
    if qs.status not in {"review", "failed"} or not qs.sections:
        raise SetError(409, f"Only a set in review can be approved (status: {qs.status}).")
    if problems := selection_problems(qs):
        raise SetError(422, " ".join(problems))
    selected = [s for s in qs.suggestions if s.selected]
    qs.status = "preparing"
    qs.approved_at = _now()
    qs.error = None
    qs.progress = {**qs.progress, "phase": "signals", "step": "signals", "done": sum(s.signal_status == "ok" for s in selected),
                   "total": len(selected), "message": "Writing scoring signals for the selected questions"}
    qs.updated_at = _now()
    db.commit()


def reopen(db: Session, qs: QuestionSet) -> None:
    if qs.status not in {"ready", "failed"}:
        raise SetError(409, f"Only a ready or failed set can be reopened (status: {qs.status}).")
    qs.status = "review"
    qs.progress = {**qs.progress, "step": "done", "message": "Reopened for review"}
    qs.updated_at = _now()
    db.commit()


def run_signals(factory: SessionFactory, set_id: str) -> None:
    with factory() as db, capture_llm_calls() as traces:
        qs = db.get(QuestionSet, set_id)
        if qs is None:
            return
        job = _Job(db, qs, traces)
        try:
            todo = [s for s in qs.suggestions if s.selected and s.signal_status != "ok"]
            total = sum(s.selected for s in qs.suggestions)
            for start in range(0, len(todo), SIGNAL_BATCH):
                batch = todo[start:start + SIGNAL_BATCH]
                results = generator.generate_signals(qs.title, qs.level, [(s.text, s.answer_points) for s in batch])
                for sug, result in zip(batch, results):
                    sug.signals, sug.extend = result.signals, result.extend
                    sug.signal_status = "ok" if result.signals else "failed"
                    sug.signal_error = result.error
                job.save(done=sum(s.selected and s.signal_status == "ok" for s in qs.suggestions), total=total)
            ready = [s for s in qs.suggestions if s.selected and s.signal_status == "ok"]
            failed = [s for s in qs.suggestions if s.selected and s.signal_status == "failed"]
            qs.status = "ready" if ready else "failed"
            qs.error = (f"{len(failed)} question(s) could not get valid signals; they are skipped in interviews."
                        if failed else None)
            job.save(step="ready", message=f"{len(ready)} questions ready for interviews")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Signal generation failed")
            db.rollback()
            qs = db.get(QuestionSet, set_id)
            job.qs = qs
            qs.status = "failed"
            qs.error = f"Signal generation stopped: {exc}"[:1000]
            job.save(step="failed", message="Signal generation stopped; press Retry")


def is_stalled(qs: QuestionSet) -> bool:
    updated = _aware(qs.updated_at)
    return qs.status in {"generating", "preparing"} and updated is not None and _now() - updated > STALE_AFTER


# ================================================================ views


def suggestion_view(s: QuestionSuggestion) -> dict:
    return {
        "id": s.id, "section_id": s.section_id, "position": s.position, "text": s.text,
        "edited": s.text != s.original_text, "original_text": s.original_text, "kind": s.kind,
        "difficulty": s.difficulty, "minutes": s.minutes, "jd_quote": s.jd_quote,
        "jd_quote_verified": s.jd_quote_verified, "answer_points": s.answer_points, "tags": s.tags,
        "warnings": s.warnings, "selected": s.selected, "signal_status": s.signal_status,
        "signal_error": s.signal_error, "signals": s.signals, "extend": s.extend,
    }


def _usage(log: list[dict]) -> dict:
    from app.voice.ledger import llm_cost

    prompt = sum(e.get("prompt_tokens") or 0 for e in log)
    completion = sum(e.get("completion_tokens") or 0 for e in log)
    return {
        "calls": len(log), "failed": sum(e.get("status") != "ok" for e in log),
        "prompt_tokens": prompt, "completion_tokens": completion,
        "latency_ms": sum(e.get("latency_ms") or 0 for e in log), "usd": llm_cost(prompt, completion),
    }


def set_view(qs: QuestionSet) -> dict:
    counts = section_counts(qs)
    selected = sum(c["selected"] for c in counts.values())
    return {
        "id": qs.id, "title": qs.title, "level": qs.level, "status": qs.status,
        "stalled": is_stalled(qs), "error": qs.error, "progress": qs.progress,
        "jd_text": qs.jd_text,
        "sections": [{**s, **counts.get(s["id"], {"total": 0, "selected": 0})} for s in qs.sections],
        "suggestions": [suggestion_view(s) for s in qs.suggestions],
        "selection": {
            "selected": selected, "min_selected": MIN_SELECTED, "problems": selection_problems(qs),
            "ready_for_interview": sum(s.selected and s.signal_status == "ok" for s in qs.suggestions),
        },
        "llm_log": qs.llm_log, "llm_usage": _usage(qs.llm_log or []), "versions": qs.versions,
        "created_at": followup_service.iso(qs.created_at), "updated_at": followup_service.iso(qs.updated_at),
        "approved_at": followup_service.iso(qs.approved_at),
    }


def list_sets(db: Session, limit: int = 25) -> list[dict]:
    rows = db.scalars(select(QuestionSet).order_by(QuestionSet.created_at.desc()).limit(limit)).all()
    return [{
        "id": q.id, "title": q.title, "level": q.level, "status": q.status, "stalled": is_stalled(q),
        "suggestions": len(q.suggestions), "selected": sum(s.selected for s in q.suggestions),
        "sections": len(q.sections), "created_at": followup_service.iso(q.created_at),
    } for q in rows]


# ================================================================ resume match + interview


def _section_labels(qs: QuestionSet) -> dict[str, str]:
    return {s["id"]: s["label"] for s in qs.sections}


def usable(qs: QuestionSet) -> list[QuestionSuggestion]:
    return [s for s in qs.suggestions if s.selected and s.signal_status == "ok"]


def match_resume(db: Session, qs: QuestionSet, resume: str, count: int) -> tuple[ResumeMatch, list[str]]:
    if qs.status != "ready":
        raise SetError(409, "Approve the selection first; matching runs on the approved questions.")
    questions = usable(qs)
    if not questions:
        raise SetError(409, "No approved question has scoring signals yet.")
    labels = _section_labels(qs)
    with capture_llm_calls() as traces:
        method, results = matcher.match(resume, [
            matcher.QuestionForMatch(q.id, q.section_id, labels.get(q.section_id, q.section_id), q.text,
                                     q.tags, q.answer_points, q.minutes, q.difficulty)
            for q in questions
        ])
    row = ResumeMatch(set_id=qs.id, resume_text=resume, method=method, results=results,
                      llm_log=[_log_entry(t) for t in traces])
    db.add(row)
    db.commit()
    db.refresh(row)
    order = [s["id"] for s in qs.sections]
    return row, matcher.recommend(results, order, min(count, len(results)))


def match_view(row: ResumeMatch, recommended: list[str]) -> dict:
    return {
        "match_id": row.id, "method": row.method, "results": row.results,
        "recommended": recommended, "llm_usage": _usage(row.llm_log or []),
        "matcher_version": matcher.MATCHER_VERSION,
    }


def create_interview(db: Session, qs: QuestionSet, *, candidate_id: str, suggestion_ids: list[str],
                     match_id: str | None) -> FollowupSession:
    if qs.status != "ready":
        raise SetError(409, "Approve the selection first.")
    by_id = {s.id: s for s in usable(qs)}
    missing = [sid for sid in suggestion_ids if sid not in by_id]
    if missing:
        raise SetError(422, "Some questions are not approved or have no signals: " + ", ".join(m[:8] for m in missing))
    if not 1 <= len(suggestion_ids) <= MAX_INTERVIEW_QUESTIONS or len(set(suggestion_ids)) != len(suggestion_ids):
        raise SetError(422, f"Choose 1-{MAX_INTERVIEW_QUESTIONS} different questions.")

    fit: dict[str, dict] = {}
    if match_id:
        row = db.get(ResumeMatch, match_id)
        if row is None or row.set_id != qs.id:
            raise SetError(404, "Unknown resume match for this question set.")
        fit = {r["suggestion_id"]: r for r in row.results}

    sections = {s["id"]: s for s in qs.sections}
    items: list[PlannedItem] = []
    plan_items: list[dict] = []
    for sid in suggestion_ids:
        sug = by_id[sid]
        section = sections.get(sug.section_id, {"label": sug.section_id, "competency": "other"})
        competency = section["competency"] if section.get("competency") not in (None, "other") else sug.section_id
        match = fit.get(sid)
        reason = (f"Resume fit {match['score']}/3 ({match['label']}): {match['reason']}" if match
                  else "Chosen by the recruiter from the approved set.")
        signals = [Signal.model_validate(s) for s in sug.signals or []]
        items.append(PlannedItem(
            competency=competency, source="question_set", ref=f"qs/{qs.id[:8]}/{sug.id[:8]}",
            question_text=sug.text, signals=signals, extend=sug.extend or "", minutes=sug.minutes,
            reason=reason, family_id=sug.id, variant_id=None,
            claim_quote=match.get("resume_quote") if match else None,
        ))
        plan_items.append({
            "competency": competency, "section_label": section["label"], "source": "question_set",
            "ref": items[-1].ref, "question": sug.text, "minutes": sug.minutes, "reason": reason,
            "claim_quote": items[-1].claim_quote, "resume_fit": match["score"] if match else None,
            "signals": [{"id": s.id, "kind": s.kind} for s in signals],
        })
    chosen = set(suggestion_ids)
    excluded = [{
        "competency": sections.get(s.section_id, {}).get("label", s.section_id),
        "ref": f"qs/{qs.id[:8]}/{s.id[:8]}",
        "reason": (f"Resume fit {fit[s.id]['score']}/3; not chosen for this interview" if s.id in fit
                   else "Approved but not chosen for this interview"),
    } for s in usable(qs) if s.id not in chosen]

    blueprint = {
        "job_id": f"qs:{qs.id}", "job_title": qs.title, "planner_version": "question-set-v1",
        "question_set_id": qs.id, "match_id": match_id, "items": plan_items, "excluded": excluded,
        "observed_competencies": ["communication"],
        "notes": [f"Built from question set '{qs.title}' ({len(usable(qs))} approved questions)."],
    }
    session = FollowupSession(
        job_id=f"qs:{qs.id}"[:64], candidate_id=candidate_id, status="active", blueprint=blueprint,
        versions={
            "question_set": qs.id, "set_prompt": SET_PROMPT_VERSION, "matcher": matcher.MATCHER_VERSION,
            "policy": POLICY_VERSION, "detector_prompt": DETECTOR_PROMPT_VERSION,
            "phraser_prompt": PHRASER_PROMPT_VERSION, "llm_provider": LLM_PROVIDER, "model": ACTIVE_MODEL_NAME,
        },
    )
    db.add(session)
    db.flush()
    followup_service.add_planned_items(db, session, items, MAX_FOLLOWUPS)
    db.commit()
    db.refresh(session)
    return session
