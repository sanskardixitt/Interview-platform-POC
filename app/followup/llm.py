"""Structured LLM calls for the follow-up engine, with a call log.

Goes through ``app.llm_client.post_generate`` so it works with Ollama or Groq,
and raises the same error types as the rest of the app so routes can map them
to HTTP status codes consistently.

Every call is recorded as an ``LLMTrace`` (prompt, raw output, parsed JSON,
attempts, tokens, latency) when a capture is active (``capture_llm_calls``).
The service persists traces next to the interview turn they belong to, so a
recruiter can see exactly what the model returned and what code did with it.
"""

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from app import observability
from app.config import ACTIVE_MODEL_NAME, GROQ_BASE_URL, LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL
from app.llm_client import groq_system_prompt, post_generate
from app.llm_service import (
    InvalidModelResponse,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
    _extract_json_object,
)

logger = logging.getLogger(__name__)
ModelT = TypeVar("ModelT", bound=BaseModel)
TIMEOUT = (10, 300)
MAX_STORED_CHARS = 20_000


# ---------------------------------------------------------------- call log


@dataclass
class LLMTrace:
    """One logical model call (it may span several attempts)."""

    purpose: str
    prompt_version: str | None
    schema_name: str
    provider: str
    model: str
    prompt: str
    request: dict[str, Any]
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "ok"  # ok | invalid (bad output every attempt) | error (call failed)
    attempt_log: list[dict[str, Any]] = field(default_factory=list)
    response_text: str | None = None
    response_json: Any = None
    error: str | None = None
    notes: list[str] = field(default_factory=list)
    latency_ms: int = 0
    rate_limit_wait_ms: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None


_bucket: ContextVar[list[LLMTrace] | None] = ContextVar("llm_traces", default=None)


@contextmanager
def capture_llm_calls() -> Iterator[list[LLMTrace]]:
    """Collect every ``call_json`` made inside the block, in call order."""
    traces: list[LLMTrace] = []
    token = _bucket.set(traces)
    try:
        yield traces
    finally:
        _bucket.reset(token)


def annotate_last_call(note: str) -> None:
    """Attach what code decided about the most recent call's output."""
    traces = _bucket.get()
    if traces:
        traces[-1].notes.append(note)


def _add_tokens(current: int | None, value: Any) -> int | None:
    return (current or 0) + value if isinstance(value, int) else current


# ---------------------------------------------------------------- the call


def call_json(
    prompt: str,
    schema: type[ModelT],
    *,
    purpose: str = "unspecified",
    prompt_version: str | None = None,
    temperature: float = 0.0,
    max_tokens: int = 2048,
    attempts: int = 2,
    seed: int = 42,
) -> ModelT:
    trace = LLMTrace(
        purpose=purpose,
        prompt_version=prompt_version,
        schema_name=schema.__name__,
        provider=LLM_PROVIDER,
        model=ACTIVE_MODEL_NAME,
        prompt=prompt[:MAX_STORED_CHARS],
        request={
            "temperature": temperature,
            "max_tokens": max_tokens,
            "seed": seed,
            "max_attempts": attempts,
            "response_format": "json",
        },
    )
    if LLM_PROVIDER == "groq":
        # The exact system message Groq receives alongside the prompt.
        trace.request["system_prompt"] = groq_system_prompt(schema.model_json_schema())[:MAX_STORED_CHARS]
    started = time.perf_counter()
    try:
        result = _call(prompt, schema, trace, temperature, max_tokens, attempts, seed)
        trace.status = "ok"
        return result
    except InvalidModelResponse as exc:
        trace.status = "invalid"
        trace.error = str(exc)[:2000]
        raise
    except Exception as exc:
        trace.status = "error"
        trace.error = f"{type(exc).__name__}: {exc}"[:2000]
        raise
    finally:
        trace.latency_ms = int((time.perf_counter() - started) * 1000)
        traces = _bucket.get()
        if traces is not None:
            traces.append(trace)
        _record_span(trace)


def _record_span(trace: LLMTrace) -> None:
    """Mirror the call into the request trace shown by the POC inspector."""
    endpoint = (
        f"{GROQ_BASE_URL}/chat/completions" if trace.provider == "groq" else f"{OLLAMA_BASE_URL}/api/generate"
    )
    observability.record(
        f"LLM · {trace.purpose.replace('_', ' ')}",
        "llm",
        duration_ms=trace.latency_ms,
        status="ok" if trace.status == "ok" else "error",
        error=trace.error,
        request={
            "endpoint": endpoint,
            "provider": trace.provider,
            "model": trace.model,
            "params": {k: v for k, v in trace.request.items() if k != "system_prompt"},
            "system_prompt": trace.request.get("system_prompt"),
            "prompt": trace.prompt,
        },
        response={"json": trace.response_json, "raw": trace.response_text, "finish_reason": trace.finish_reason},
        # ``notes`` is the live list: code annotations added after the call still show up.
        meta={
            "prompt_version": trace.prompt_version,
            "schema": trace.schema_name,
            "attempts": len(trace.attempt_log),
            "prompt_tokens": trace.prompt_tokens,
            "completion_tokens": trace.completion_tokens,
            "rate_limit_wait_ms": trace.rate_limit_wait_ms,
            "code_notes": trace.notes,
        },
    )


def _call(
    prompt: str,
    schema: type[ModelT],
    trace: LLMTrace,
    temperature: float,
    max_tokens: int,
    attempts: int,
    seed: int,
) -> ModelT:
    current_prompt = prompt
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        entry: dict[str, Any] = {"attempt": attempt}
        if current_prompt != prompt:
            entry["feedback"] = current_prompt[len(prompt):].strip()[:2000]
        trace.attempt_log.append(entry)
        attempt_started = time.perf_counter()
        try:
            response = post_generate(
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": current_prompt,
                    "stream": False,
                    "think": False,
                    "format": schema.model_json_schema(),
                    "options": {"temperature": temperature, "num_predict": max_tokens, "seed": seed},
                },
                timeout=TIMEOUT,
            )
        except requests.Timeout as exc:
            entry["error"] = "timeout"
            raise OllamaTimeoutError("The model did not respond in time.") from exc
        except requests.ConnectionError as exc:
            entry["error"] = f"connection: {exc}"[:500]
            raise OllamaConnectionError(f"Could not reach the model: {exc}") from exc
        except requests.RequestException as exc:
            entry["error"] = f"request: {exc}"[:500]
            raise OllamaRequestError(f"Model request failed: {exc}") from exc
        finally:
            entry["latency_ms"] = int((time.perf_counter() - attempt_started) * 1000)

        payload = response.json() if response.ok else None
        if not response.ok:
            try:
                body = response.json()
                detail = body.get("error", "")
                wait = body.get("rate_limit_wait_s")
                if isinstance(wait, (int, float)):
                    trace.rate_limit_wait_ms += int(wait * 1000)
            except (ValueError, AttributeError):
                detail = ""
            entry["error"] = f"HTTP {response.status_code}" + (f": {detail}" if detail else "")
            raise OllamaRequestError(
                f"Model returned HTTP {response.status_code}" + (f": {detail}" if detail else "")
            )

        payload = payload if isinstance(payload, dict) else {}
        raw = payload.get("response", "") or ""
        trace.response_text = raw[:MAX_STORED_CHARS]
        trace.response_json = None  # never show an earlier attempt's JSON as this one's
        trace.model = payload.get("model") or trace.model
        trace.finish_reason = payload.get("done_reason")
        trace.prompt_tokens = _add_tokens(trace.prompt_tokens, payload.get("prompt_eval_count"))
        trace.completion_tokens = _add_tokens(trace.completion_tokens, payload.get("eval_count"))
        wait = payload.get("rate_limit_wait_s")
        if isinstance(wait, (int, float)):
            trace.rate_limit_wait_ms += int(wait * 1000)
        entry.update({
            "raw": raw[:MAX_STORED_CHARS],
            "finish_reason": trace.finish_reason,
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
        })
        try:
            if payload.get("done_reason") == "length":
                raise ValueError("Output was truncated by the token limit.")
            parsed = _extract_json_object(raw)
            trace.response_json = parsed  # exactly what the model sent, before validation
            return schema.model_validate(parsed)
        except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
            last_error = exc
            entry["error"] = str(exc)[:1000]
            logger.warning(
                "Invalid %s from model (attempt %d/%d): %s | raw=%r",
                schema.__name__, attempt, attempts, exc, raw[:300],
            )
            current_prompt = (
                f"{prompt}\n\nYour previous reply was rejected: {str(exc)[:600]}\n"
                "Return corrected JSON only."
            )
    raise InvalidModelResponse(
        f"Model returned invalid {schema.__name__} after {attempts} attempts: {last_error}"
    ) from last_error
