import json
import logging
import re
from typing import Any

import requests

from app.config import OLLAMA_BASE_URL, OLLAMA_MODEL
from app.schemas import QuestionSet

logger = logging.getLogger(__name__)

OLLAMA_CONNECT_TIMEOUT_SECONDS = 10
OLLAMA_READ_TIMEOUT_SECONDS = 600
NUM_PREDICT = 4096
MAX_ATTEMPTS = 3


class OllamaConnectionError(RuntimeError):
    pass


class OllamaTimeoutError(RuntimeError):
    pass


class OllamaRequestError(RuntimeError):
    pass


class InvalidModelResponse(ValueError):
    pass


def _strip_thinking_block(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return re.sub(r"(?s)<think>.*?</think>", "", text).strip()


def _extract_json_object(raw_text: str) -> Any:
    cleaned = _strip_thinking_block(raw_text)
    if not cleaned:
        raise ValueError("Ollama returned an empty response.")

    cleaned = cleaned.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace >= first_brace:
        cleaned = cleaned[first_brace : last_brace + 1]

    return json.loads(cleaned)


def _normalize_question_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise TypeError("Ollama response must be a JSON object.")

    questions = payload.get("questions")
    if not isinstance(questions, list):
        raise ValueError("Ollama JSON does not contain a 'questions' list.")

    normalized_questions: list[dict[str, Any]] = []
    for item in questions:
        if not isinstance(item, dict):
            normalized_questions.append(item)
            continue

        normalized = dict(item)
        for canonical, alias in (
            ("relevant_skill", "skill"),
            ("reasoning", "why"),
            ("expected_answer_topics", "expected_topics"),
        ):
            if canonical not in normalized and alias in normalized:
                normalized[canonical] = normalized.pop(alias)

        category = normalized.get("category")
        if isinstance(category, str):
            category_aliases = {
                "technical": "Technical",
                "behavior": "Behavioral",
                "behavioral": "Behavioral",
                "behaviour": "Behavioral",
                "behavioural": "Behavioral",
                "situational": "Situational",
            }
            normalized["category"] = category_aliases.get(
                category.strip().casefold(), category
            )

        difficulty = normalized.get("difficulty")
        if isinstance(difficulty, str):
            difficulty_aliases = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}
            normalized["difficulty"] = difficulty_aliases.get(
                difficulty.strip().casefold(), difficulty
            )

        topics = normalized.get("expected_answer_topics")
        if isinstance(topics, str):
            normalized["expected_answer_topics"] = [topics]

        normalized_questions.append(normalized)

    return {"questions": normalized_questions}


def generate_structured_response(prompt: str) -> QuestionSet:
    last_error: InvalidModelResponse | None = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        done_reason: str | None = None
        raw_response = ""
        try:
            response = requests.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "format": QuestionSet.model_json_schema(),
                    "think": False,
                    "options": {"temperature": 0.3, "num_predict": NUM_PREDICT},
                },
                timeout=(OLLAMA_CONNECT_TIMEOUT_SECONDS, OLLAMA_READ_TIMEOUT_SECONDS),
            )
        except requests.Timeout as exc:
            logger.warning(
                "Ollama generation failed: attempt=%d/%d done_reason=%r "
                "raw_response=%r exception=%r",
                attempt,
                MAX_ATTEMPTS,
                done_reason,
                raw_response,
                exc,
            )
            raise OllamaTimeoutError(
                "Ollama did not finish generating questions within "
                f"{OLLAMA_READ_TIMEOUT_SECONDS} seconds. The local model may be busy; "
                "please try again."
            ) from exc
        except requests.ConnectionError as exc:
            logger.warning(
                "Ollama generation failed: attempt=%d/%d done_reason=%r "
                "raw_response=%r exception=%r",
                attempt,
                MAX_ATTEMPTS,
                done_reason,
                raw_response,
                exc,
            )
            raise OllamaConnectionError(
                f"Could not connect to Ollama at {OLLAMA_BASE_URL}: {exc}"
            ) from exc
        except requests.RequestException as exc:
            logger.warning(
                "Ollama generation failed: attempt=%d/%d done_reason=%r "
                "raw_response=%r exception=%r",
                attempt,
                MAX_ATTEMPTS,
                done_reason,
                raw_response,
                exc,
            )
            raise OllamaRequestError(f"Request to Ollama failed: {exc}") from exc

        if not response.ok:
            try:
                error_detail = response.json().get("error", "")
            except (ValueError, AttributeError):
                error_detail = ""
            detail = f": {error_detail}" if error_detail else ""
            exc = OllamaRequestError(
                f"Ollama returned HTTP {response.status_code}{detail}"
            )
            logger.warning(
                "Ollama generation failed: attempt=%d/%d done_reason=%r "
                "raw_response=%r exception=%r",
                attempt,
                MAX_ATTEMPTS,
                done_reason,
                response.text[:500],
                exc,
            )
            raise exc

        try:
            raw_response = response.text[:500]
            payload: Any = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Ollama response must be a JSON object.")
            done_reason = payload.get("done_reason")
            response_content = payload.get("response", "")
            raw_response = (
                response_content
                if isinstance(response_content, str)
                else repr(response_content)
            )
            if done_reason == "length":
                raise InvalidModelResponse(
                    "Output truncated by Ollama after reaching the token limit."
                )
            if not isinstance(response_content, str):
                raise TypeError("Ollama response field is not text.")
            if payload.get("error"):
                raise ValueError(f"Ollama error: {payload['error']}")
            cleaned_payload = _extract_json_object(raw_response)
            normalized_payload = _normalize_question_payload(cleaned_payload)
            return QuestionSet.model_validate(normalized_payload)
        except InvalidModelResponse as exc:
            last_error = exc
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            last_error = InvalidModelResponse(
                "Ollama returned a response that did not match the required "
                f"question format: {exc}"
            )
            last_error.__cause__ = exc

        logger.warning(
            "Ollama generation failed: attempt=%d/%d done_reason=%r "
            "raw_response=%r exception=%r",
            attempt,
            MAX_ATTEMPTS,
            done_reason,
            raw_response[:500],
            last_error,
        )

    raise InvalidModelResponse(
        f"Ollama failed to return valid questions after {MAX_ATTEMPTS} attempts. "
        f"Last failure: {last_error}"
    ) from last_error
