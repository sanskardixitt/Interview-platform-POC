"""Interview planner: choose one question per competency for a job.

Three steps, each explainable to a recruiter:
1. Hard filters (approved, level, time budget, difficulty band, not already
   seen by this candidate). Every exclusion is recorded with its reason.
2. Ranking: relevance to the job description minus an overuse penalty.
3. Variant choice: the least-used variant of the winning family.

Competencies tested through a resume template get a generated resume probe;
if that is impossible (no resume, or generation fails its checks) the planner
falls back to the bank and says so.
"""

import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from app.followup.bank import JobCompetency, JobProfile, QuestionBank, QuestionFamily, Signal
from app.followup.generation import GenerationRejected, ResumeProbe, generate_resume_probe
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)

logger = logging.getLogger(__name__)
PLANNER_VERSION = "planner-v1"
OVERUSE_PENALTY = 0.1


@dataclass(frozen=True)
class PlannedItem:
    competency: str
    source: str  # "bank" | "resume_template"
    ref: str  # family_id@vN/variant or template_id@vN
    question_text: str
    signals: list[Signal]
    extend: str
    minutes: int
    reason: str
    family_id: str | None = None
    variant_id: str | None = None
    claim_quote: str | None = None


@dataclass
class Blueprint:
    job_id: str
    items: list[PlannedItem] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    observed_competencies: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "planner_version": PLANNER_VERSION,
            "items": [
                {
                    "competency": i.competency, "source": i.source, "ref": i.ref,
                    "question": i.question_text, "minutes": i.minutes, "reason": i.reason,
                    "claim_quote": i.claim_quote,
                    "signals": [{"id": s.id, "kind": s.kind} for s in i.signals],
                }
                for i in self.items
            ],
            "excluded": self.excluded,
            "observed_competencies": self.observed_competencies,
            "notes": self.notes,
        }


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _relevance(family: QuestionFamily, jd_words: set[str], jd_lower: str) -> int:
    hits = 0
    for tag in family.tags:
        tag_words = _words(tag)
        if tag_words and (tag_words <= jd_words or tag.lower() in jd_lower):
            hits += 1
    return hits


def _exclusion(family: QuestionFamily, job: JobProfile, need: JobCompetency, seen: set[str]) -> str | None:
    if family.status != "approved":
        return f"status is {family.status}" + (f": {family.retired_reason}" if family.retired_reason else "")
    if family.level != job.level:
        return f"level {family.level}, job needs {job.level}"
    if family.minutes > need.max_minutes:
        return f"takes {family.minutes} min, budget is {need.max_minutes}"
    low, high = need.difficulty
    if not low <= family.difficulty <= high:
        return f"difficulty {family.difficulty} outside {low}-{high}"
    if family.family_id in seen:
        return "candidate has already seen this question"
    return None


def pick_bank_question(
    bank: QuestionBank,
    job: JobProfile,
    need: JobCompetency,
    *,
    jd_text: str,
    usage: Mapping[str, int],
    variant_usage: Mapping[str, int],
    seen_by_candidate: set[str],
    excluded: list[dict],
) -> PlannedItem | None:
    jd_words, jd_lower = _words(jd_text), jd_text.lower()
    eligible: list[tuple[float, QuestionFamily, int]] = []
    for family in bank.questions.values():
        if family.competency != need.competency:
            continue
        reason = _exclusion(family, job, need, seen_by_candidate)
        if reason:
            excluded.append({"competency": need.competency, "ref": family.ref, "reason": reason})
            continue
        relevance = _relevance(family, jd_words, jd_lower)
        score = relevance - OVERUSE_PENALTY * usage.get(family.family_id, 0)
        eligible.append((score, family, relevance))
    if not eligible:
        return None
    eligible.sort(key=lambda row: (-row[0], row[1].family_id))
    score, family, relevance = eligible[0]
    variant = min(
        family.variants,
        key=lambda v: (variant_usage.get(f"{family.family_id}/{v.variant_id}", 0), v.variant_id),
    )
    used = usage.get(family.family_id, 0)
    return PlannedItem(
        competency=need.competency,
        source="bank",
        ref=f"{family.ref}/{variant.variant_id}",
        question_text=variant.prompt,
        signals=list(family.signals),
        extend=family.extend,
        minutes=family.minutes,
        reason=(
            f"Best of {len(eligible)} eligible: {relevance} tag(s) match the JD, "
            f"used {used} time(s) before; least-used variant '{variant.variant_id}'."
        ),
        family_id=family.family_id,
        variant_id=variant.variant_id,
    )


ResumeProbeFn = Callable[..., ResumeProbe]


def plan_interview(
    bank: QuestionBank,
    job: JobProfile,
    *,
    jd_text: str,
    resume_text: str | None,
    usage: Mapping[str, int] | None = None,
    variant_usage: Mapping[str, int] | None = None,
    seen_by_candidate: set[str] | None = None,
    resume_probe_fn: ResumeProbeFn | None = None,
) -> Blueprint:
    resume_probe_fn = resume_probe_fn or generate_resume_probe
    usage = usage or {}
    variant_usage = variant_usage or {}
    seen = seen_by_candidate or set()
    blueprint = Blueprint(job_id=job.job_id)

    for need in job.competencies:
        if need.tested_through == "observed":
            blueprint.observed_competencies.append(need.competency)
            continue

        if need.tested_through == "resume_template":
            template = bank.resume_templates[need.resume_template]
            if resume_text and resume_text.strip():
                try:
                    probe = resume_probe_fn(resume_text, template)
                    blueprint.items.append(PlannedItem(
                        competency=need.competency,
                        source="resume_template",
                        ref=f"{template.template_id}@v{template.version}",
                        question_text=probe.question,
                        signals=probe.signals,
                        extend=template.extend,
                        minutes=template.minutes,
                        reason="Personalised from the resume with a fixed template and fixed signals.",
                        claim_quote=probe.claim_quote,
                    ))
                    continue
                except (GenerationRejected, InvalidModelResponse, OllamaConnectionError,
                        OllamaRequestError, OllamaTimeoutError) as exc:
                    logger.warning("Resume probe failed; falling back to the bank: %s", exc)
                    blueprint.notes.append(
                        f"Resume probe for {need.competency} failed ({exc}); used a bank question instead."
                    )
            else:
                blueprint.notes.append(
                    f"No resume supplied, so {need.competency} uses a bank question."
                )

        item = pick_bank_question(
            bank, job, need, jd_text=jd_text, usage=usage, variant_usage=variant_usage,
            seen_by_candidate=seen, excluded=blueprint.excluded,
        )
        if item is None:
            blueprint.notes.append(
                f"Gap: no eligible bank question for {need.competency}. "
                "Draft one with POST /api/v2/bank/drafts and have an SME approve it."
            )
        else:
            blueprint.items.append(item)
    return blueprint
