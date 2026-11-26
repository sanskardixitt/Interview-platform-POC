"""Question bank: competencies, jobs, question families and resume templates.

Content lives as JSON files under ``question_bank/`` and is reviewed through pull
requests. Every file is validated on load (schema plus cross-references), so a
broken question fails CI instead of reaching a candidate.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BANK_DIR = Path(__file__).resolve().parents[2] / "question_bank"

SignalKind = Literal["core", "supporting", "red_flag"]
Level = Literal["junior", "mid", "senior", "staff"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Signal(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    kind: SignalKind
    description: str = Field(min_length=10)
    # Probe: asked when the signal is absent. Red flags are never probed for.
    probe: str
    # Challenge: asked when the signal is shallow, or when a red flag shows up.
    challenge: str = Field(min_length=10)
    # Words a follow-up must not contain, so it never hands over the answer.
    leak_terms: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def probe_required_unless_red_flag(self) -> "Signal":
        if self.kind != "red_flag" and len(self.probe.strip()) < 10:
            raise ValueError(f"Signal {self.id} needs a probe question.")
        return self


def _validate_signal_set(signals: list[Signal], owner: str) -> list[Signal]:
    ids = [signal.id for signal in signals]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{owner}: duplicate signal ids.")
    if sum(signal.kind == "core" for signal in signals) < 2:
        raise ValueError(f"{owner}: needs at least 2 core signals.")
    return signals


class Variant(_Strict):
    variant_id: str = Field(pattern=r"^[a-z0-9]{1,8}$")
    label: str
    prompt: str = Field(min_length=20)


class QuestionFamily(_Strict):
    family_id: str = Field(pattern=r"^[a-z0-9-]{3,64}$")
    version: int = Field(ge=1)
    status: Literal["draft", "approved", "retired"]
    retired_reason: str | None = None
    competency: str
    secondary_competencies: list[str] = Field(default_factory=list)
    level: Level
    difficulty: int = Field(ge=1, le=5)
    mode: Literal["text"]
    minutes: int = Field(ge=1, le=60)
    tags: list[str]
    variants: list[Variant] = Field(min_length=1)
    signals: list[Signal]
    extend: str = Field(min_length=10)

    @field_validator("signals")
    @classmethod
    def check_signals(cls, value: list[Signal]) -> list[Signal]:
        return _validate_signal_set(value, "question")

    @model_validator(mode="after")
    def check_variants_and_status(self) -> "QuestionFamily":
        ids = [variant.variant_id for variant in self.variants]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.family_id}: duplicate variant ids.")
        if self.status == "retired" and not self.retired_reason:
            raise ValueError(f"{self.family_id}: retired questions need a retired_reason.")
        return self

    @property
    def ref(self) -> str:
        return f"{self.family_id}@v{self.version}"


class ResumeTemplate(_Strict):
    template_id: str = Field(pattern=r"^[a-z0-9-]{3,64}$")
    version: int = Field(ge=1)
    status: Literal["draft", "approved", "retired"]
    competency: str
    secondary_competencies: list[str] = Field(default_factory=list)
    difficulty: int = Field(ge=1, le=5)
    minutes: int = Field(ge=1, le=60)
    claim_type: str
    # Metric templates only make sense for a claim with a number in it.
    claim_requires_number: bool = False
    question_guidance: str
    signals: list[Signal]
    extend: str = Field(min_length=10)

    @field_validator("signals")
    @classmethod
    def check_signals(cls, value: list[Signal]) -> list[Signal]:
        return _validate_signal_set(value, "resume template")


class Competency(_Strict):
    id: str
    label: str
    description: str
    rubric_version: str
    levels: dict[Literal["1", "2", "3", "4"], str]

    @field_validator("levels")
    @classmethod
    def all_four_levels(cls, value: dict[str, str]) -> dict[str, str]:
        if set(value) != {"1", "2", "3", "4"}:
            raise ValueError("BARS rubric needs anchors for levels 1-4.")
        return value


class CompetencyLibrary(_Strict):
    library_version: str
    competencies: list[Competency]


class JobCompetency(_Strict):
    competency: str
    weight: int = Field(ge=0, le=100)
    must_have: bool
    tested_through: Literal["bank", "resume_template", "observed"]
    resume_template: str | None = None
    max_minutes: int = Field(ge=0)
    difficulty: tuple[int, int]


class JobProfile(_Strict):
    job_id: str
    title: str
    level: Level
    jd_file: str
    max_followups_per_question: int = Field(ge=0, le=5)
    competencies: list[JobCompetency]

    @model_validator(mode="after")
    def weights_sum_to_100(self) -> "JobProfile":
        if sum(item.weight for item in self.competencies) != 100:
            raise ValueError(f"{self.job_id}: competency weights must sum to 100.")
        return self

    def jd_text(self) -> str:
        path = BANK_DIR.parent / self.jd_file
        return path.read_text(encoding="utf-8") if path.exists() else ""


class QuestionBank(_Strict):
    competencies: dict[str, Competency]
    library_version: str
    questions: dict[str, QuestionFamily]
    resume_templates: dict[str, ResumeTemplate]
    jobs: dict[str, JobProfile]

    @model_validator(mode="after")
    def cross_references(self) -> "QuestionBank":
        known = set(self.competencies)
        items: list[tuple[str, str, list[str]]] = [
            (q.family_id, q.competency, q.secondary_competencies)
            for q in self.questions.values()
        ] + [
            (t.template_id, t.competency, t.secondary_competencies)
            for t in self.resume_templates.values()
        ]
        for owner, primary, secondary in items:
            unknown = {primary, *secondary} - known
            if unknown:
                raise ValueError(f"{owner}: unknown competencies {sorted(unknown)}.")
        for job in self.jobs.values():
            for item in job.competencies:
                if item.competency not in known:
                    raise ValueError(f"{job.job_id}: unknown competency {item.competency}.")
                if item.tested_through == "resume_template" and (
                    item.resume_template not in self.resume_templates
                ):
                    raise ValueError(
                        f"{job.job_id}: unknown resume template {item.resume_template}."
                    )
        return self


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_bank(root: Path = BANK_DIR) -> QuestionBank:
    library = CompetencyLibrary.model_validate(_read_json(root / "competencies.json"))
    questions = {}
    for path in sorted((root / "questions").glob("*.json")):
        family = QuestionFamily.model_validate(_read_json(path))
        if path.stem != family.family_id:
            raise ValueError(f"{path.name}: file name must match family_id.")
        questions[family.family_id] = family
    templates = {}
    for path in sorted((root / "resume_templates").glob("*.json")):
        template = ResumeTemplate.model_validate(_read_json(path))
        templates[template.template_id] = template
    jobs = {}
    for path in sorted((root / "jobs").glob("*.json")):
        job = JobProfile.model_validate(_read_json(path))
        jobs[job.job_id] = job
    return QuestionBank(
        competencies={c.id: c for c in library.competencies},
        library_version=library.library_version,
        questions=questions,
        resume_templates=templates,
        jobs=jobs,
    )


@lru_cache(maxsize=1)
def get_bank() -> QuestionBank:
    return load_bank()
