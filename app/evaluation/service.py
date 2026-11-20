import logging
from decimal import Decimal
from typing import Any, Iterable, Mapping

from app.evaluation.evidence import prepare_answer, verify_prepared_evidence
from app.evaluation.flags import generate_review_flags
from app.evaluation.ollama import call_evaluation
from app.evaluation.prompts import PROMPT_VERSION, build_evaluation_prompt
from app.evaluation.schemas import ModelEvaluation
from app.evaluation.scoring import compute_final_score
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
)


SCORING_VERSION = "weighted-v1"
logger = logging.getLogger(__name__)


def _rubric_data(rubric: Any) -> dict[str, Any]:
    if isinstance(rubric, dict):
        return rubric
    if hasattr(rubric, "dimensions"):
        dimensions = rubric.dimensions
        return {
            "name": getattr(rubric, "name", "default"),
            "version": getattr(rubric, "version", "v1"),
            "dimensions": dimensions,
        }
    raise TypeError("Rubric must be a dictionary or rubric object.")


def evaluate(
    question: Mapping[str, Any],
    rubric: Any,
    answer: str,
) -> tuple[ModelEvaluation, list[dict], dict[str, Any]]:
    rubric_data = _rubric_data(rubric)
    dimensions = rubric_data["dimensions"]
    if not isinstance(dimensions, list):
        raise ValueError("Rubric dimensions must be a list.")

    weights: dict[str, int] = {}
    rubric_prompt_dimensions: list[dict[str, Any]] = []
    for dimension in dimensions:
        if hasattr(dimension, "__dict__"):
            dimension = {
                "key": dimension.key,
                "label": dimension.label,
                "weight": dimension.weight,
                "description": dimension.description,
            }
        weight = dimension["weight"]
        weights[dimension["key"]] = weight
        rubric_prompt_dimensions.append({
            "dimension": dimension["key"],
            "label": dimension["label"],
            "description": dimension.get("description", ""),
            "scale_anchors": dimension.get("scale_anchors", {}),
        })

    prompt = build_evaluation_prompt(
        dict(question),
        [str(question.get("relevant_skill", ""))],
        list(question.get("expected_answer_topics", [])),
        rubric_prompt_dimensions,
        answer,
    )
    model_eval, raw_model_output, attempts = call_evaluation(prompt)

    keys = [item.dimension for item in model_eval.dimension_assessments]
    if len(keys) != len(set(keys)):
        raise ValueError("Model returned duplicate dimensions.")
    if set(keys) != set(weights):
        raise ValueError("Model dimensions do not exactly match the rubric.")

    prepared_answer = prepare_answer(answer)

    def verify_attempt(model_result: ModelEvaluation) -> tuple[list[dict], dict[str, bool]]:
        evidence_rows: list[dict] = []
        evidence_verified: dict[str, bool] = {}
        for assessment in model_result.dimension_assessments:
            evidence_verified[assessment.dimension] = False
            for evidence in assessment.evidence:
                match = verify_prepared_evidence(prepared_answer, evidence.quote)
                evidence_verified[assessment.dimension] |= match.verified
                evidence_rows.append({
                    "dimension": assessment.dimension,
                    "quote": evidence.quote,
                    "supports": evidence.supports,
                    "verified": match.verified,
                    "match_type": match.match_type,
                    "start_offset": match.start_offset,
                    "end_offset": match.end_offset,
                })
        return evidence_rows, evidence_verified

    evidence_rows, evidence_verified = verify_attempt(model_eval)

    missing_high_score = any(
        assessment.suggested_score >= 3
        and not evidence_verified.get(assessment.dimension, False)
        for assessment in model_eval.dimension_assessments
    )
    if missing_high_score:
        failed_quotes = [
            row["quote"] for row in evidence_rows
            if not row["verified"]
        ]
        rerun_prompt = prompt + "\n\nAdditional verification note: The following quotes failed verification and must not be used: " + "; ".join(failed_quotes)
        try:
            rerun_eval, rerun_raw_output, rerun_attempts = call_evaluation(rerun_prompt)
            rerun_keys = [item.dimension for item in rerun_eval.dimension_assessments]
            if len(rerun_keys) != len(set(rerun_keys)) or set(rerun_keys) != set(weights):
                raise ValueError("Rerun model dimensions do not exactly match the rubric.")
            rerun_rows, rerun_verified = verify_attempt(rerun_eval)
        except (
            InvalidModelResponse,
            OllamaConnectionError,
            OllamaRequestError,
            OllamaTimeoutError,
            ValueError,
        ) as exc:
            logger.warning(
                "Evidence-verification retry failed; retaining first evaluation: %s",
                exc,
            )
        else:
            rerun_failing = sum(
                assessment.suggested_score >= 3
                and not rerun_verified.get(assessment.dimension, False)
                for assessment in rerun_eval.dimension_assessments
            )
            original_failing = sum(
                assessment.suggested_score >= 3
                and not evidence_verified.get(assessment.dimension, False)
                for assessment in model_eval.dimension_assessments
            )
            if rerun_failing <= original_failing:
                model_eval = rerun_eval
                raw_model_output = rerun_raw_output
                evidence_rows = rerun_rows
                evidence_verified = rerun_verified
            attempts += rerun_attempts

    scores = {
        assessment.dimension: assessment.suggested_score
        for assessment in model_eval.dimension_assessments
    }
    final_score, weighted = compute_final_score(scores, weights)
    observations = model_eval.overall_observations
    requires_review, review_reasons = generate_review_flags(
        answer,
        [
            {
                "dimension": assessment.dimension,
                "suggested_score": assessment.suggested_score,
                "confidence": assessment.confidence,
            }
            for assessment in model_eval.dimension_assessments
        ],
        evidence_verified,
        observations.incorrect_or_contradictory_claims,
        evidence_rows,
    )
    result = {
        "model": model_eval,
        "evidence": evidence_rows,
        "evidence_verified": evidence_verified,
        "final_score": final_score,
        "weighted_points": weighted,
        "requires_human_review": requires_review,
        "review_reasons": review_reasons,
        "attempts": attempts,
        "raw_model_output": raw_model_output,
    }
    return model_eval, evidence_rows, result
