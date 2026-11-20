from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


ANSWER_COMPLETENESS_VALUES = ("Poor", "Fair", "Good", "Excellent")


class ModelEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str = Field(min_length=1)
    supports: str = Field(min_length=1)

    @field_validator("quote")
    @classmethod
    def quote_limit(cls, value: str) -> str:
        if len(value.split()) > 25:
            raise ValueError("Evidence quote must be at most 25 words.")
        return value


class DimensionAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: str = Field(min_length=1)
    evidence: list[ModelEvidence] = Field(max_length=3)
    missing_points: list[str]
    reason: str = Field(min_length=1)
    suggested_score: int
    confidence: str

    @field_validator("suggested_score")
    @classmethod
    def integer_score(cls, value: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("suggested_score must be an integer")
        if not 1 <= value <= 5:
            raise ValueError("suggested_score must be from 1 to 5")
        return value

    @field_validator("confidence")
    @classmethod
    def valid_confidence(cls, value: str) -> str:
        if value not in {"high", "medium", "low"}:
            raise ValueError("confidence must be high, medium, or low")
        return value


class OverallObservations(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strengths: list[str] = Field(max_length=3)
    weaknesses: list[str] = Field(max_length=3)
    incorrect_or_contradictory_claims: list[str] = Field(max_length=3)
    answer_completeness: Literal["Poor", "Fair", "Good", "Excellent"]


class ModelEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension_assessments: list[DimensionAssessment]
    overall_observations: OverallObservations

    @field_validator("dimension_assessments")
    @classmethod
    def exactly_four_unique_dimensions(
        cls, value: list[DimensionAssessment]
    ) -> list[DimensionAssessment]:
        if len(value) != 4:
            raise ValueError("Model output must contain exactly four rubric dimensions.")
        keys = [assessment.dimension for assessment in value]
        if len(keys) != len(set(keys)):
            raise ValueError("Model output contains duplicate dimensions.")
        return value


class ReviewReason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    message: str
    severity: str
    dimension: str | None = None


class ReportEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str
    supports: str
    verified: bool
    match_type: str
    start_offset: int | None = None
    end_offset: int | None = None


class ReportDimension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    label: str
    suggested_score: int
    weight: int
    weighted_points: float
    reason: str
    confidence: str
    missing_points: list[str]
    evidence_verified: bool
    evidence: list[ReportEvidence]


class RubricReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    version: str
    final_score: float | None
    max_score: int = 100
    score_calculated_by: str = "backend"
    dimension_scores: dict[str, int]
    dimensions: list[ReportDimension]


class EvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evaluation_id: str
    status: str
    interview_id: str
    question_id: str
    rubric: RubricReport
    final_score: float | None
    max_score: int = 100
    score_calculated_by: str = "backend"
    dimension_scores: dict[str, int]
    dimensions: list[ReportDimension]
    strengths: list[str]
    weaknesses: list[str]
    answer_completeness: str | None
    incorrect_or_contradictory_claims: list[str]
    requires_human_review: bool
    review_reasons: list[ReviewReason]
    model: str | None = None
    prompt_version: str = "eval-v1"
    rubric_version: str
    scoring_version: str = "weighted-v1"
    created_at: str
