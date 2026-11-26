"""Single entry point for model calls.

Callers build an Ollama ``/api/generate`` request body. With ``LLM_PROVIDER=ollama``
it is sent to Ollama unchanged. With ``LLM_PROVIDER=groq`` it is translated to
Groq's OpenAI-compatible chat completions API, and the reply is converted back
into Ollama's response shape so existing parsing, retry and validation logic
keeps working.
"""

import json
import logging
import time
from typing import Any

import requests

from app.config import (
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_MODEL,
    LLM_PROVIDER,
    OLLAMA_BASE_URL,
)

logger = logging.getLogger(__name__)
RATE_LIMIT_RETRIES = 4
MAX_RATE_LIMIT_WAIT_SECONDS = 60.0


class _OllamaShapedResponse:
    """Minimal stand-in for ``requests.Response`` carrying an Ollama-style body."""

    def __init__(self, ok: bool, status_code: int, payload: dict[str, Any]):
        self.ok = ok
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


def post_generate(json: dict[str, Any], timeout: Any) -> Any:  # noqa: A002 - mirrors requests API
    if LLM_PROVIDER == "groq":
        return _post_groq(json, timeout)
    return requests.post(f"{OLLAMA_BASE_URL}/api/generate", json=json, timeout=timeout)


def groq_system_prompt(schema: Any) -> str:
    """The system message sent with every Groq call (shared with the call log)."""
    system = "Respond with a single valid JSON object only. No prose, no markdown fences."
    if isinstance(schema, dict):
        system += "\nThe JSON object must conform to this JSON Schema:\n" + json.dumps(schema)
    return system


def _post_groq(body: dict[str, Any], timeout: Any) -> _OllamaShapedResponse:
    if not GROQ_API_KEY:
        return _OllamaShapedResponse(
            False, 401, {"error": "GROQ_API_KEY is not set in .env"}
        )

    options = body.get("options") or {}
    system = groq_system_prompt(body.get("format"))

    request_body: dict[str, Any] = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": body.get("prompt", "")},
        ],
        "response_format": {"type": "json_object"},
        "temperature": options.get("temperature", 0),
        "max_completion_tokens": options.get("num_predict", 4096),
    }
    if "seed" in options:
        request_body["seed"] = options["seed"]

    # Free-tier Groq limits tokens per minute. On HTTP 429, wait for the
    # server-suggested retry-after (capped) and try again instead of failing.
    # The total wait is reported back so call logs can explain slow calls.
    waited = 0.0
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        response = requests.post(
            f"{GROQ_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json=request_body,
            timeout=timeout,
        )
        if response.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
            break
        try:
            wait = float(response.headers.get("retry-after", "5"))
        except ValueError:
            wait = 5.0
        wait = min(max(wait, 1.0), MAX_RATE_LIMIT_WAIT_SECONDS)
        logger.warning(
            "Groq rate limit hit; retrying in %.1fs (%d/%d)",
            wait,
            attempt + 1,
            RATE_LIMIT_RETRIES,
        )
        time.sleep(wait)
        waited += wait

    meta = {"rate_limit_wait_s": round(waited, 1)}
    if not response.ok:
        try:
            error = response.json().get("error") or {}
        except ValueError:
            error = {"message": response.text[:300]}
        if not isinstance(error, dict):
            error = {"message": str(error)}
        # Groq rejects JSON-mode output that is not valid JSON. Hand the failed
        # text back as a normal response so the caller's retry loop handles it.
        if error.get("code") == "json_validate_failed":
            return _OllamaShapedResponse(
                True,
                200,
                {"response": error.get("failed_generation") or "", "done_reason": "stop", **meta},
            )
        return _OllamaShapedResponse(
            False,
            response.status_code,
            {"error": f"Groq: {error.get('message', 'request failed')}", **meta},
        )

    data = response.json()
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    return _OllamaShapedResponse(
        True,
        200,
        {
            "model": data.get("model", GROQ_MODEL),
            "provider": "groq",
            "response": (choice.get("message") or {}).get("content") or "",
            "done_reason": "length" if choice.get("finish_reason") == "length" else "stop",
            "prompt_eval_count": usage.get("prompt_tokens"),
            "eval_count": usage.get("completion_tokens"),
            **meta,
        },
    )


def check_groq() -> tuple[str, str]:
    if not GROQ_API_KEY:
        return "unconfigured", "GROQ_API_KEY is not set."
    try:
        response = requests.get(
            f"{GROQ_BASE_URL}/models",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            timeout=5,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        return "unreachable", f"Groq could not be reached ({type(exc).__name__})."
    return "ok", f"Groq is reachable (model {GROQ_MODEL})."
