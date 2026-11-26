"""Request tracing for the POC inspector.

Every ``/api`` request gets a request id (``X-Request-ID``, accepted from the
client when well-formed, otherwise generated) that is echoed in the response
together with a ``Server-Timing`` header and written to the access log.

When ``INSPECTOR_ENABLED`` is on, the request is also recorded as a
``RequestTrace``: what came in, what went out, and a list of spans for the work
done in between (STT/TTS vendor HTTP calls, LLM calls, policy decisions). The
inspector UI fetches it from ``GET /api/v2/traces/{request_id}``.

Secrets never reach a trace: sensitive headers are masked by name, and every
stored string is scrubbed of the values of ``*_KEY`` / ``*_SECRET`` /
``*_TOKEN`` / ``*_PASSWORD`` environment variables (defence in depth, in case a
vendor echoes a key back in an error body).

Traces live in a bounded in-memory ring buffer: they are a debugging aid, not
an audit log, and they disappear on restart.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app import config

logger = logging.getLogger("app.access")

MAX_TRACES = 500
MAX_CAPTURED_BODY = 64 * 1024
MAX_STRING = 4000
REDACTED = "[REDACTED]"
SENSITIVE_HEADERS = {
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "xi-api-key", "api-subscription-key", "x-api-key", "api-key",
}
_SECRET_ENV = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD)$", re.IGNORECASE)
_URL_CREDENTIALS = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_SESSION_IN_PATH = re.compile(r"/(?:exam|sessions)/([0-9a-fA-F-]{36})")
# Paths whose traffic is not worth tracing (the inspector polling itself, audio bytes).
_UNTRACED = ("/api/v2/traces", "/api/v2/inspector", "/api/v2/voice/audio", "/api/v2/voice/answers")


# ---------------------------------------------------------------- redaction


def _secret_values() -> list[str]:
    values = {v for k, v in os.environ.items() if _SECRET_ENV.search(k) and len(v.strip()) >= 8}
    return sorted(values, key=len, reverse=True)


def redact(text: str) -> str:
    for value in _secret_values():
        text = text.replace(value, REDACTED)
    return _URL_CREDENTIALS.sub(rf"\1{REDACTED}@", text)


def redact_headers(headers: Any) -> dict[str, str]:
    items = headers.items() if hasattr(headers, "items") else headers
    return {
        str(k): (REDACTED if str(k).lower() in SENSITIVE_HEADERS else redact(str(v)))
        for k, v in items
    }


def shrink(value: Any, limit: int = MAX_STRING) -> Any:
    """Redact and truncate a JSON-like value so a trace stays small and safe.

    Long strings (base64 audio, full prompts) are cut with a note of their size.
    """
    if isinstance(value, str):
        value = redact(value)
        return value if len(value) <= limit else f"{value[:limit]}… [{len(value):,} chars total]"
    if isinstance(value, dict):
        return {str(k): shrink(v, limit) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [shrink(v, limit) for v in value[:200]]
        if len(value) > 200:
            items.append(f"… {len(value) - 200} more items")
        return items
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return shrink(str(value), limit)


def describe_bytes(content: bytes, content_type: str) -> Any:
    """Readable preview of an HTTP body: JSON parsed, text as text, binary as a size note."""
    ct = (content_type or "").lower()
    if not content:
        return None
    if "json" in ct:
        try:
            return shrink(json.loads(content))
        except ValueError:
            pass
    if ct.startswith("text/") or "json" in ct or "x-www-form-urlencoded" in ct:
        return shrink(content.decode("utf-8", errors="replace"))
    return f"<{ct or 'binary'}: {len(content):,} bytes>"


# ---------------------------------------------------------------- model


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class Span:
    id: str
    parent_id: str | None
    name: str
    kind: str  # http | vendor | llm | logic
    start_ms: float
    duration_ms: float | None = None
    status: str = "ok"
    request: Any = None
    response: Any = None
    meta: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "parent_id": self.parent_id, "name": self.name, "kind": self.kind,
            "start_ms": round(self.start_ms, 1),
            "duration_ms": None if self.duration_ms is None else round(self.duration_ms, 1),
            "status": self.status, "request": shrink(self.request), "response": shrink(self.response),
            "meta": shrink(self.meta), "error": None if self.error is None else redact(self.error),
        }


@dataclass
class RequestTrace:
    request_id: str
    method: str
    path: str
    query: str
    started_at: str
    session_id: str | None
    t0: float = field(default_factory=time.perf_counter)
    status_code: int | None = None
    duration_ms: float | None = None
    request: dict[str, Any] = field(default_factory=dict)
    response: dict[str, Any] = field(default_factory=dict)
    spans: list[Span] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self.t0) * 1000

    def add(self, span: Span) -> None:
        with self._lock:
            self.spans.append(span)

    def summary(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id, "method": self.method, "path": self.path,
            "status_code": self.status_code, "duration_ms": self.duration_ms,
            "started_at": self.started_at, "session_id": self.session_id,
            "span_count": len(self.spans),
            "errors": sum(s.status != "ok" for s in self.spans),
        }

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            spans = [s.as_dict() for s in self.spans]
        return {**self.summary(), "query": self.query, "request": self.request,
                "response": self.response, "spans": spans}


class TraceStore:
    def __init__(self, capacity: int = MAX_TRACES):
        self._items: OrderedDict[str, RequestTrace] = OrderedDict()
        self._capacity = capacity
        self._lock = threading.Lock()

    def put(self, trace: RequestTrace) -> None:
        with self._lock:
            self._items[trace.request_id] = trace
            self._items.move_to_end(trace.request_id)
            while len(self._items) > self._capacity:
                self._items.popitem(last=False)

    def get(self, request_id: str) -> RequestTrace | None:
        with self._lock:
            return self._items.get(request_id)

    def recent(self, session_id: str | None = None, limit: int = 50) -> list[RequestTrace]:
        with self._lock:
            items = list(self._items.values())
        if session_id:
            items = [t for t in items if t.session_id == session_id]
        return items[::-1][:limit]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


STORE = TraceStore()
_trace: ContextVar[RequestTrace | None] = ContextVar("request_trace", default=None)
_parent: ContextVar[str | None] = ContextVar("trace_parent_span", default=None)
_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def current_trace() -> RequestTrace | None:
    return _trace.get()


def current_request_id() -> str | None:
    return _request_id.get()


def _new_span(name: str, kind: str, **kw: Any) -> Span | None:
    trace = _trace.get()
    if trace is None:
        return None
    span = Span(id=uuid.uuid4().hex[:12], parent_id=_parent.get(), name=name, kind=kind,
                start_ms=trace.elapsed_ms(), **kw)
    trace.add(span)
    return span


@contextmanager
def span(name: str, kind: str = "logic", *, request: Any = None, meta: dict | None = None) -> Iterator[Span]:
    """Time a block of work. Nested spans (and vendor HTTP calls) become its children."""
    trace = _trace.get()
    current = _new_span(name, kind, request=request, meta=dict(meta or {}))
    if current is None:  # tracing off: hand back a throwaway span so callers need no checks
        yield Span(id="", parent_id=None, name=name, kind=kind, start_ms=0)
        return
    token = _parent.set(current.id)
    try:
        yield current
    except BaseException as exc:
        current.status = "error"
        current.error = f"{type(exc).__name__}: {exc}"[:2000]
        raise
    finally:
        _parent.reset(token)
        current.duration_ms = trace.elapsed_ms() - current.start_ms


def record(name: str, kind: str = "logic", *, duration_ms: float = 0, status: str = "ok",
           request: Any = None, response: Any = None, meta: dict | None = None,
           error: str | None = None) -> None:
    """Add an already-finished piece of work (it ended now and took ``duration_ms``)."""
    trace = _trace.get()
    if trace is None:
        return
    current = _new_span(name, kind, request=request, response=response, meta=dict(meta or {}),
                        status=status, error=error)
    if current:
        current.start_ms = max(0.0, trace.elapsed_ms() - duration_ms)
        current.duration_ms = duration_ms


# ---------------------------------------------------------------- outbound HTTP (httpx hooks)


async def _on_request(request: Any) -> None:
    trace = _trace.get()
    if trace is None:
        return
    try:
        body = describe_bytes(request.content, request.headers.get("content-type", ""))
    except Exception:  # streaming/multipart bodies are not readable here
        body = f"<{request.headers.get('content-type', 'stream')}>"
    request.extensions["trace_span"] = _new_span(
        f"{request.method} {request.url.host}{request.url.path}", "http",
        request={
            "method": request.method,
            "url": redact(str(request.url)),
            "headers": redact_headers(request.headers),
            "body": body,
        },
    )


async def _on_response(response: Any) -> None:
    current: Span | None = response.request.extensions.get("trace_span")
    trace = _trace.get()
    if current is None or trace is None:
        return
    current.duration_ms = trace.elapsed_ms() - current.start_ms
    current.meta["timing"] = "time to response headers"
    content_type = response.headers.get("content-type", "")
    body: Any
    if "json" in content_type or content_type.startswith("text/") or response.status_code >= 400:
        await response.aread()  # small JSON/text/error bodies only; audio streams stay untouched
        body = describe_bytes(response.content, content_type)
    else:
        body = f"<{content_type or 'binary'} stream, read by the caller>"
    current.response = {
        "status": response.status_code,
        "headers": redact_headers(response.headers),
        "body": body,
    }
    if response.status_code >= 400:
        current.status = "error"


HTTPX_EVENT_HOOKS = {"request": [_on_request], "response": [_on_response]}


# ---------------------------------------------------------------- inbound (ASGI middleware)


class RequestTracingMiddleware:
    """Pure ASGI middleware (no BaseHTTPMiddleware) so streaming and context vars work."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        incoming = headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.match(incoming) else uuid.uuid4().hex
        path: str = scope.get("path", "")
        traced = config.INSPECTOR_ENABLED and path.startswith("/api/") and not path.startswith(_UNTRACED)
        match = _SESSION_IN_PATH.search(path)
        trace = RequestTrace(
            request_id=request_id, method=scope.get("method", ""), path=path,
            query=redact(scope.get("query_string", b"").decode("latin-1")),
            started_at=_now_iso(), session_id=match.group(1) if match else None,
        ) if traced else None
        if trace:
            trace.request = {"headers": redact_headers(headers), "content_type": headers.get("content-type", "")}

        req_type = headers.get("content-type", "")
        capture_request = trace is not None and "json" in req_type
        req_body = bytearray()
        req_size = 0
        state: dict[str, Any] = {"status": 500, "content_type": ""}
        resp_body = bytearray()
        started = time.perf_counter()

        async def receive_wrapper() -> dict:
            nonlocal req_size
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                req_size += len(chunk)
                if capture_request and len(req_body) < MAX_CAPTURED_BODY:
                    req_body.extend(chunk[: MAX_CAPTURED_BODY - len(req_body)])
            return message

        async def send_wrapper(message: dict) -> None:
            if message["type"] == "http.response.start":
                state["status"] = message["status"]
                raw = list(message.get("headers", []))
                state["content_type"] = next(
                    (v.decode("latin-1") for k, v in raw if k.lower() == b"content-type"), ""
                )
                elapsed = (time.perf_counter() - started) * 1000
                raw.append((b"x-request-id", request_id.encode()))
                raw.append((b"server-timing", f"app;dur={elapsed:.1f}".encode()))
                message = {**message, "headers": raw}
            elif message["type"] == "http.response.body" and trace is not None:
                if "json" in state["content_type"] and len(resp_body) < MAX_CAPTURED_BODY:
                    resp_body.extend(message.get("body", b"")[: MAX_CAPTURED_BODY - len(resp_body)])
            await send(message)

        trace_token = _trace.set(trace)
        id_token = _request_id.set(request_id)
        try:
            await self.app(scope, receive_wrapper, send_wrapper)
        finally:
            duration = (time.perf_counter() - started) * 1000
            _trace.reset(trace_token)
            _request_id.reset(id_token)
            if path.startswith("/api/") and not path.startswith(_UNTRACED):
                logger.info(
                    "request_id=%s method=%s path=%s status=%s duration_ms=%.0f",
                    request_id, scope.get("method"), path, state["status"], duration,
                )
            if trace is not None:
                trace.status_code = state["status"]
                trace.duration_ms = round(duration, 1)
                trace.request["size_bytes"] = req_size
                if capture_request:
                    trace.request["body"] = describe_bytes(bytes(req_body), req_type)
                elif req_size:
                    trace.request["body"] = f"<{req_type or 'body'}: {req_size:,} bytes>"
                trace.response = {
                    "content_type": state["content_type"],
                    "body": describe_bytes(bytes(resp_body), state["content_type"]),
                }
                STORE.put(trace)
