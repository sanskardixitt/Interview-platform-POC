"""End-to-end v2 API flow with the LLM parts replaced by deterministic fakes."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.db_models import Base, FollowupTurn
from app.followup import detector, phraser, planner
from app.followup.detector import Observation
from app.followup.generation import ResumeProbe
from app.followup.phraser import Phrasing
from app.llm_service import OllamaConnectionError
from app.main import app


def fake_detect(question, signals, transcript):
    """A signal is 'present' when its id appears in the candidate's words."""
    said = " ".join(text for role, text in transcript if role == "candidate")
    return [
        Observation(s.id, "present", "present", s.id, True, "exact", "fake")
        if s.id in said else
        Observation(s.id, "absent", "absent", None, False, "none", "fake")
        for s in signals
    ]


def fake_phrase(*, action, template, signal, last_answer, main_question):
    return Phrasing(f"[{action}] {template}", "llm")


def fake_probe(resume, template):
    return ResumeProbe(template.template_id, template.version,
                       "Cut merchant settlement delay from 24 hours to 15 minutes",
                       "You cut settlement delay to 15 minutes. What was the bottleneck?",
                       list(template.signals))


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
    monkeypatch.setattr(detector, "detect_signals", fake_detect)
    monkeypatch.setattr(phraser, "phrase_followup", fake_phrase)
    monkeypatch.setattr(planner, "generate_resume_probe", fake_probe)
    try:
        with TestClient(app) as test_client:
            yield test_client, factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def start(client, candidate="cand-1", resume="Cut merchant settlement delay from 24 hours to 15 minutes"):
    response = client.post("/api/v2/sessions", json={"candidate_id": candidate, "resume_text": resume})
    assert response.status_code == 201, response.text
    return response.json()


def answer(client, session_id, text):
    return client.post(f"/api/v2/sessions/{session_id}/answers", json={"answer": text})


def test_session_starts_with_blueprint_and_verbatim_main_question(client) -> None:
    http, _ = client
    session = start(http)
    assert [i["competency"] for i in session["blueprint"]["items"]] == [
        "system_design_tradeoffs", "backend_engineering", "ownership_impact",
    ]
    assert session["current"]["kind"] == "main"
    assert session["current"]["prompt"] == session["items"][0]["question"]
    assert session["versions"]["policy"] == "followup-policy-v1"


def test_signal_driven_flow_probe_then_supporting_then_extend_then_next_question(client) -> None:
    http, _ = client
    sid = start(http)["session_id"]

    step = answer(http, sid, "I'd use immutable_ledger and consistency_over_latency.").json()
    assert step["step"]["decision"]["action"] == "probe"
    assert step["session"]["current"]["kind"] == "probe"
    assert "client times out and retries" in step["session"]["current"]["prompt"]

    step = answer(http, sid, "idempotent_retries via a unique request id.").json()
    assert step["session"]["current"]["kind"] == "probe"
    assert "primary database is down" in step["session"]["current"]["prompt"]

    step = answer(http, sid, "primary_failure: we fail over to a sync replica.").json()
    assert step["step"]["decision"]["action"] == "extend"

    step = answer(http, sid, "Reconcile daily from ledger entries.").json()
    assert step["step"]["decision"]["action"] == "end"
    assert step["session"]["current"] == {
        "item_id": step["session"]["items"][1]["item_id"], "position": 2, "kind": "main",
        "prompt": step["session"]["items"][1]["question"],
    }

    first = step["session"]["items"][0]
    states = {s["id"]: s for s in first["signals"]}
    assert states["immutable_ledger"]["elicited"] == "unprompted"
    assert states["idempotent_retries"]["elicited"] == "prompted"
    assert states["cached_balance_without_invalidation"]["status"] == "absent"
    assert [t["kind"] for t in first["turns"]] == ["main", "probe", "probe", "extend"]
    assert all(t["decision_reason"] for t in first["turns"])


def test_evidence_arriving_a_turn_after_its_probe_is_still_prompted(client) -> None:
    """Regression from the live run: the probe for idempotency got a weak reply and
    the fix only came on the next turn, which targeted a different signal."""
    http, _ = client
    sid = start(http)["session_id"]
    answer(http, sid, "immutable_ledger and consistency_over_latency")  # -> probe idempotent_retries
    answer(http, sid, "we'd just retry")                                 # -> probe primary_failure
    step = answer(http, sid, "oh, idempotent_retries with a unique id").json()
    states = {s["id"]: s for s in step["session"]["items"][0]["signals"]}
    assert states["idempotent_retries"]["status"] == "present"
    assert states["idempotent_retries"]["elicited"] == "prompted"
    assert states["immutable_ledger"]["elicited"] == "unprompted"


def test_full_interview_completes_and_rejects_further_answers(client) -> None:
    http, _ = client
    sid = start(http)["session_id"]
    for _ in range(30):
        session = http.get(f"/api/v2/sessions/{sid}").json()
        if session["status"] == "completed":
            break
        signals = session["items"][session["current"]["position"] - 1]["signals"]
        everything = " ".join(s["id"] for s in signals if s["kind"] != "red_flag")
        assert answer(http, sid, everything).status_code == 200
    assert session["status"] == "completed"
    assert all(item["status"] == "done" for item in session["items"])
    late = answer(http, sid, "one more thing")
    assert late.status_code == 409


def test_model_failure_saves_nothing_and_resubmission_works(client, monkeypatch) -> None:
    http, factory = client
    sid = start(http)["session_id"]

    def down(*args, **kwargs):
        raise OllamaConnectionError("model offline")

    monkeypatch.setattr(detector, "detect_signals", down)
    failed = answer(http, sid, "immutable_ledger")
    assert failed.status_code == 503
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(FollowupTurn)
                         .where(FollowupTurn.answer_text.is_not(None))) == 0

    monkeypatch.setattr(detector, "detect_signals", fake_detect)
    assert answer(http, sid, "immutable_ledger").status_code == 200


def test_second_interview_for_same_candidate_avoids_seen_questions(client) -> None:
    http, _ = client
    start(http, candidate="repeat")
    second = start(http, candidate="repeat")
    refs = [i["ref"] for i in second["blueprint"]["items"]]
    assert not any(r.startswith(("payment-ledger", "webhook-consumer")) for r in refs)
    assert any("Gap" in n for n in second["blueprint"]["notes"])


def test_validation_and_not_found(client) -> None:
    http, _ = client
    assert http.post("/api/v2/sessions", json={"candidate_id": "x", "job_id": "nope"}).status_code == 404
    assert http.post("/api/v2/sessions", json={"candidate_id": ""}).status_code == 422
    assert answer(http, "missing", "hi").status_code == 404
    sid = start(http)["session_id"]
    assert answer(http, sid, "   ").status_code == 422


FORBIDDEN_FOR_CANDIDATES = (
    "signal", "observation", "decision", "reason", "quote", "elicited", "probe",
    "challenge", "extend", "phrasing", "ref", "blueprint", "competency", "red_flag",
)


def _all_keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _all_keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _all_keys(v)}
    return set()


def test_candidate_exam_api_never_reveals_what_is_evaluated(client) -> None:
    http, _ = client
    sid = start(http)["session_id"]
    exam = http.get(f"/api/v2/exam/{sid}").json()
    assert exam["current"]["kind"] == "question"
    assert exam["total_questions"] == 3

    after = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": "immutable_ledger only"}).json()
    assert after["current"]["kind"] == "follow_up"  # never "probe"/"challenge"
    assert after["current"]["thread"][0]["answer"] == "immutable_ledger only"

    for payload in (exam, after):
        leaked = {k for k in _all_keys(payload) if any(word in k for word in FORBIDDEN_FOR_CANDIDATES)}
        assert not leaked, leaked
        text = str(payload)
        assert "immutable_ledger" not in text.replace("immutable_ledger only", "")
        assert "Core signal" not in text


def test_candidate_exam_errors_are_friendly(client, monkeypatch) -> None:
    http, _ = client
    assert http.get("/api/v2/exam/nope").json()["detail"] == "This interview link is not valid."
    sid = start(http)["session_id"]

    def down(*args, **kwargs):
        raise OllamaConnectionError("internal host 10.0.0.5 refused")

    monkeypatch.setattr(detector, "detect_signals", down)
    response = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": "hello there"})
    assert response.status_code == 503
    assert "10.0.0.5" not in response.text  # internal errors never reach candidates
    assert "Nothing was lost" in response.json()["detail"]


def test_timestamps_are_utc_with_offset(client) -> None:
    http, _ = client
    sid = start(http)["session_id"]
    exam = http.get(f"/api/v2/exam/{sid}").json()
    assert exam["current"]["question_started_at"].endswith("Z")
    assert exam["server_time"].endswith("Z")
    assert http.get(f"/api/v2/sessions/{sid}").json()["created_at"].endswith("Z")


def test_session_list_is_newest_first(client) -> None:
    http, _ = client
    first = start(http, candidate="a")["session_id"]
    second = start(http, candidate="b")["session_id"]
    listed = [s["session_id"] for s in http.get("/api/v2/sessions").json()]
    assert listed.index(second) < listed.index(first)


def test_spa_route_blocks_path_traversal(client) -> None:
    http, _ = client
    for path in ("/app/../app/main.py", "/app/..%2F..%2Fapp%2Fmain.py", "/app/%2e%2e/.env"):
        response = http.get(path)
        assert "OLLAMA" not in response.text and "import" not in response.text[:200]


def test_bank_and_samples_endpoints(client) -> None:
    http, _ = client
    bank = http.get("/api/v2/bank").json()
    assert {q["ref"] for q in bank["questions"]} >= {"payment-ledger@v1", "rate-limiter@v1"}
    samples = http.get("/api/v2/samples").json()
    assert "Aman" in samples["resume_text"]
