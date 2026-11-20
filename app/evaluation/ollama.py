import json
import logging
from typing import Any

import requests
from pydantic import ValidationError

from app.config import (
    EVAL_NUM_CTX,
    EVAL_NUM_PREDICT,
    EVAL_SEED,
    EVAL_TEMPERATURE,
    EVAL_THINK,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
)
from app.evaluation.schemas import ANSWER_COMPLETENESS_VALUES, ModelEvaluation
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
    _extract_json_object,
    _strip_thinking_block,
)

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def call_evaluation(prompt: str) -> tuple[ModelEvaluation, dict[str, Any], int]:
    attempts = 0
    last_error: InvalidModelResponse | None = None
    retry_prompt = prompt
    ollama_options = {
        "temperature": EVAL_TEMPERATURE,
        "seed": EVAL_SEED,
        "num_ctx": EVAL_NUM_CTX,
        "num_predict": EVAL_NUM_PREDICT,
    }

    for attempt in range(1, MAX_ATTEMPTS + 1):
        attempts = attempt
        raw_response = ""
        done_reason: str | None = None
        parsed: Any = None
        try:
            response = requests.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": retry_prompt,
                    "stream": False,
                    "think": EVAL_THINK,
                    "format": ModelEvaluation.model_json_schema(),
                    "options": ollama_options,
                },
                timeout=(10, 600),
            )
        except requests.Timeout as exc:
            raise OllamaTimeoutError(
                "Ollama did not finish evaluating the answer within 600 seconds."
            ) from exc
        except requests.ConnectionError as exc:
            raise OllamaConnectionError(
                f"Could not connect to Ollama at {OLLAMA_BASE_URL}: {exc}"
            ) from exc
        except requests.RequestException as exc:
            raise OllamaRequestError(f"Request to Ollama failed: {exc}") from exc

        if not response.ok:
            try:
                detail = response.json().get("error", "")
            except (ValueError, AttributeError):
                detail = ""
            raise OllamaRequestError(
                f"Ollama returned HTTP {response.status_code}"
                + (f": {detail}" if detail else "")
            )

        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Ollama response must be a JSON object.")
            prompt_eval_count = payload.get("prompt_eval_count")
            if isinstance(prompt_eval_count, int) and prompt_eval_count >= EVAL_NUM_CTX * 0.9:
                logger.warning(
                    "Ollama prompt evaluation count %d is near num_ctx %d.",
                    prompt_eval_count,
                    EVAL_NUM_CTX,
                )
            done_reason = payload.get("done_reason")
            raw_response = payload.get("response", "")
            if not isinstance(raw_response, str):
                raise TypeError("Ollama response field is not text.")
            if done_reason == "length":
                raise InvalidModelResponse("Output truncated")
            if payload.get("error"):
                raise ValueError(payload["error"])
            cleaned = _strip_thinking_block(raw_response)
            parsed = _extract_json_object(cleaned)
            model_eval = ModelEvaluation.model_validate(parsed)
            return model_eval, payload, attempts
        except ValidationError as exc:
            last_error = InvalidModelResponse(
                f"Ollama returned invalid evaluation JSON: {exc}"
            )
            feedback: list[str] = []
            for error in exc.errors():
                location = error["loc"]
                if "answer_completeness" in location:
                    feedback.append(
                        "overall_observations.answer_completeness must be exactly "
                        f"one of {', '.join(ANSWER_COMPLETENESS_VALUES)}."
                    )
                if (
                    len(location) >= 5
                    and location[0] == "dimension_assessments"
                    and location[2] == "evidence"
                    and location[-1] == "quote"
                    and isinstance(error.get("input"), str)
                ):
                    quote = error["input"]
                    word_count = len(quote.split())
                    if word_count > 25:
                        assessment_index = location[1]
                        evidence_index = location[3]
                        assessments = (
                            parsed.get("dimension_assessments", [])
                            if isinstance(parsed, dict)
                            else []
                        )
                        assessment = (
                            assessments[assessment_index]
                            if isinstance(assessment_index, int)
                            and assessment_index < len(assessments)
                            else {}
                        )
                        dimension = (
                            assessment.get("dimension", f"index {assessment_index}")
                            if isinstance(assessment, dict)
                            else f"index {assessment_index}"
                        )
                        feedback.append(
                            f"Dimension {dimension!r}, evidence quote "
                            f"#{evidence_index + 1} has {word_count} words "
                            f"(maximum 25): {json.dumps(quote, ensure_ascii=False)}. "
                            "Replace only this quote with the shortest meaningful "
                            "exact substring from the candidate answer, preserving "
                            "its wording and punctuation; do not paraphrase."
                        )
            if feedback:
                retry_prompt = (
                    f"{prompt}\n\nValidation error in the previous response:\n- "
                    + "\n- ".join(feedback)
                    + "\nCorrect only the listed invalid field(s); preserve all "
                    "other fields. If no relevant exact evidence exists for that "
                    "dimension, return an empty evidence array. Return corrected JSON."
                )
        except InvalidModelResponse as exc:
            last_error = exc
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            last_error = InvalidModelResponse(
                f"Ollama returned invalid evaluation JSON: {exc}"
            )

        logger.warning(
            "Evaluation Ollama failure: attempt=%d/%d done_reason=%r "
            "raw_response=%r exception=%r",
            attempt,
            MAX_ATTEMPTS,
            done_reason,
            raw_response[:500],
            last_error,
        )

    raise InvalidModelResponse(
        f"Invalid model output after {MAX_ATTEMPTS} attempts. "
        f"Last failure: {last_error}"
    ) from last_error
