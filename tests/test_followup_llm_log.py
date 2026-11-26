"""The model call log: what the model returned, and what code did with it."""

import json

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.db_models import Base
from app.followup import llm
from app.llm_service import InvalidModelResponse, OllamaConnectionError
from app.main import app


class Echo(BaseModel):
    question: str


class FakeResponse:
    def __init__(self, payload: dict, ok: bool = True, status_code: int = 200):
        self.ok, self.status_code, self._payload = ok, status_code, payload

    def json(self) -> dict:
        return self._payload


def model_reply(obj, **extra) -> FakeResponse:
    text = obj if isinstance(obj, str) else json.dumps(obj)
    return FakeResponse({
        "response": text, "done_reason": "stop", "model": "fake-model",
        "prompt_eval_count": 120, "eval_count": 30, **extra,
    })


# ------------------------------------------------------------------ call_json


def test_successful_call_is_logged_with_the_models_exact_json(monkeypatch) -> None:
    reply = {"question": "What happens on a retry?", "confidence": "high"}  # extra key the schema ignores
    monkeypatch.setattr(llm, "post_generate", lambda **kw: model_reply(reply, rate_limit_wait_s=2.5))
    with llm.capture_llm_calls() as traces:
        result = llm.call_json("PROMPT TEXT", Echo, purpose="phrase_followup", prompt_version="v9")
        llm.annotate_last_call("Passed guardrails.")
    assert result.question == "What happens on a retry?"
    (t,) = traces
    assert (t.purpose, t.prompt_version, t.schema_name, t.status) == ("phrase_followup", "v9", "Echo", "ok")
    assert t.response_json == reply  # what the model sent, not the validated model
    assert t.prompt == "PROMPT TEXT"
    assert (t.prompt_tokens, t.completion_tokens, t.model) == (120, 30, "fake-model")
    assert t.rate_limit_wait_ms == 2500
    assert t.notes == ["Passed guardrails."]
    assert t.latency_ms >= 0 and len(t.attempt_log) == 1


def test_invalid_output_is_retried_and_both_attempts_are_logged(monkeypatch) -> None:
    replies = iter([model_reply("not json at all"), model_reply({"question": "Fixed?"})])
    monkeypatch.setattr(llm, "post_generate", lambda **kw: next(replies))
    with llm.capture_llm_calls() as traces:
        llm.call_json("P", Echo, purpose="x")
    (t,) = traces
    assert t.status == "ok"
    assert len(t.attempt_log) == 2
    assert t.attempt_log[0]["raw"] == "not json at all" and t.attempt_log[0]["error"]
    assert "rejected" in t.attempt_log[1]["feedback"]
    assert t.response_json == {"question": "Fixed?"}
    assert (t.prompt_tokens, t.completion_tokens) == (240, 60)  # summed across attempts


def test_output_that_never_validates_is_logged_as_invalid(monkeypatch) -> None:
    monkeypatch.setattr(llm, "post_generate", lambda **kw: model_reply({"wrong": 1}))
    with llm.capture_llm_calls() as traces, pytest.raises(InvalidModelResponse):
        llm.call_json("P", Echo, purpose="x")
    assert traces[0].status == "invalid"
    assert traces[0].response_json == {"wrong": 1}


def test_connection_failure_is_logged_as_error(monkeypatch) -> None:
    def down(**kw):
        raise requests.ConnectionError("dns down")

    monkeypatch.setattr(llm, "post_generate", down)
    with llm.capture_llm_calls() as traces, pytest.raises(OllamaConnectionError):
        llm.call_json("P", Echo, purpose="x")
    assert traces[0].status == "error"
    assert "dns down" in traces[0].error
    assert traces[0].attempt_log[0]["error"].startswith("connection")


def test_calls_outside_a_capture_are_not_logged_and_do_not_fail(monkeypatch) -> None:
    monkeypatch.setattr(llm, "post_generate", lambda **kw: model_reply({"question": "Q?"}))
    assert llm.call_json("P", Echo).question == "Q?"
    llm.annotate_last_call("ignored")  # no capture active: a no-op


def test_groq_calls_record_the_system_message(monkeypatch) -> None:
    monkeypatch.setattr(llm, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(llm, "post_generate", lambda **kw: model_reply({"question": "Q?"}))
    with llm.capture_llm_calls() as traces:
        llm.call_json("P", Echo)
    assert "JSON Schema" in traces[0].request["system_prompt"]


# ------------------------------------------------------------------ through the API

RESUME = "Cut merchant settlement delay from 24 hours to 15 minutes by moving to Kafka."
ANSWER = "We keep an immutable ledger of entries and never update balances in place."
STATE = {"detection_down": False}


def fake_model(*, json: dict, timeout) -> FakeResponse:  # noqa: A002 - mirrors post_generate
    prompt = json["prompt"]
    if "strict technical interview observer" in prompt:
        if STATE["detection_down"]:
            raise requests.ConnectionError("dns down")
        return model_reply({"signals": [
            {"id": "immutable_ledger", "status": "present", "quote": "keep an immutable ledger of entries",
             "rationale": "Says entries are immutable.", "confidence": "high"},
            {"id": "idempotent_retries", "status": "present", "quote": "we dedupe with a request id",
             "rationale": "Invented quote."},
        ]})
    if "Rewrite the follow-up" in prompt:
        return model_reply({"question": "What do you write to the database when one user pays another 500 rupees?"})
    if "probes a claim from a candidate's resume" in prompt:
        return model_reply({
            "claim_quote": "Cut merchant settlement delay from 24 hours to 15 minutes",
            "question": "You cut settlement delay from 24 hours to 15 minutes. What was the real bottleneck?",
        })
    raise AssertionError(f"unexpected prompt: {prompt[:80]}")


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:",
                           connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    monkeypatch.setattr(llm, "post_generate", fake_model)
    STATE["detection_down"] = False
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def start(http) -> dict:
    response = http.post("/api/v2/sessions", json={"candidate_id": "log-1", "resume_text": RESUME})
    assert response.status_code == 201, response.text
    return response.json()


def test_each_call_is_linked_to_the_turn_it_belongs_to(client) -> None:
    session = start(client)
    resume_item = next(i for i in session["items"] if i["source"] == "resume_template")
    (probe_call,) = resume_item["llm_calls"]
    assert probe_call["purpose"] == "resume_probe" and probe_call["status"] == "ok"
    assert "Accepted" in probe_call["notes"][0]
    assert session["llm_calls"] == []  # nothing failed during planning

    sid = session["session_id"]
    assert client.post(f"/api/v2/sessions/{sid}/answers", json={"answer": ANSWER}).status_code == 200
    view = client.get(f"/api/v2/sessions/{sid}").json()
    first, follow_up = view["items"][0]["turns"]
    assert [c["purpose"] for c in first["llm_calls"]] == ["detect_signals"]
    assert [c["purpose"] for c in follow_up["llm_calls"]] == ["phrase_followup"]
    assert follow_up["template_text"]  # the reviewed template the wording started from
    assert view["llm_usage"]["calls"] == 3
    assert view["llm_usage"]["prompt_tokens"] == 360


def test_call_detail_shows_raw_json_prompt_and_what_code_did(client) -> None:
    sid = start(client)["session_id"]
    client.post(f"/api/v2/sessions/{sid}/answers", json={"answer": ANSWER})
    view = client.get(f"/api/v2/sessions/{sid}").json()
    call_id = view["items"][0]["turns"][0]["llm_calls"][0]["id"]

    detail = client.get(f"/api/v2/llm-calls/{call_id}").json()
    assert detail["response_json"]["signals"][0]["confidence"] == "high"  # raw, extras kept
    assert ANSWER in detail["prompt"]
    assert detail["schema_name"] == "_ModelDetection"
    assert detail["request"]["temperature"] == 0.0
    # The invented quote was caught by code, and the note says so.
    assert "Code verified 1 of 2" in detail["notes"][0]
    assert "downgraded" in detail["notes"][0]


def test_failed_step_keeps_its_call_log_but_saves_nothing_else(client) -> None:
    sid = start(client)["session_id"]
    STATE["detection_down"] = True
    response = client.post(f"/api/v2/sessions/{sid}/answers", json={"answer": ANSWER})
    assert response.status_code == 503

    view = client.get(f"/api/v2/sessions/{sid}").json()
    turn = view["items"][0]["turns"][0]
    assert turn["answer"] is None  # the answer itself was rolled back
    (failed,) = turn["llm_calls"]
    assert failed["status"] == "error" and failed["step_saved"] is False

    STATE["detection_down"] = False  # the resubmit succeeds and adds a second call
    assert client.post(f"/api/v2/sessions/{sid}/answers", json={"answer": ANSWER}).status_code == 200
    calls = client.get(f"/api/v2/sessions/{sid}").json()["items"][0]["turns"][0]["llm_calls"]
    assert [(c["status"], c["step_saved"]) for c in calls] == [("error", False), ("ok", True)]


def test_candidates_never_see_the_call_log(client) -> None:
    sid = start(client)["session_id"]
    client.post(f"/api/v2/exam/{sid}/answers", json={"answer": ANSWER})
    view = client.get(f"/api/v2/sessions/{sid}").json()
    call_ids = [c["id"] for i in view["items"] for t in i["turns"] for c in t["llm_calls"]]
    assert call_ids

    exam_text = client.get(f"/api/v2/exam/{sid}").text
    assert "llm" not in exam_text.lower()
    assert not any(call_id in exam_text for call_id in call_ids)


def test_unknown_call_is_404(client) -> None:
    assert client.get("/api/v2/llm-calls/nope").status_code == 404
