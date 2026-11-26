"""JD -> 50 suggestions -> selection -> signals -> resume match -> interview, with a fake LLM."""

import random
import re

import pytest

from app.followup import llm as followup_llm
from app.question_sets import generator, matcher
from app.question_sets import service as qs_service
from tests.test_followup_api import client  # noqa: F401  (pytest fixture)

JD = (
    "Senior Backend Engineer, Payments. You will design and run the ledger and payment APIs that move money "
    "for millions of users. Build idempotent payment APIs and webhook consumers in Python and Go. "
    "Own PostgreSQL schema design, transactions and migrations at scale. "
    "Debug production incidents across Kafka, Redis and Kubernetes, and lead blameless postmortems. "
    "Work closely with product, risk and finance teams; mentor two engineers."
)
RESUME = (
    "Aman Verma, backend engineer. At PayFast I built idempotent payment APIs in Go for UPI collections. "
    "Migrated the ledger to PostgreSQL with zero downtime. Cut p99 latency from 900 ms to 120 ms. "
    "Ran on-call for Kafka consumers and wrote postmortems."
)
SECTIONS = [
    ("System design", "system_design_tradeoffs", 30, "design and run the ledger and payment APIs"),
    ("Payments APIs", "backend_engineering", 25, "Build idempotent payment APIs and webhook consumers"),
    ("Data & storage", "other", 15, "Own PostgreSQL schema design, transactions and migrations at scale"),
    ("Production debugging", "production_debugging", 20, "Debug production incidents across Kafka, Redis and Kubernetes"),
    ("Collaboration", "collaboration", 10, ""),
]
VOCAB = ("ledger refund webhook retry queue shard replica cache index lock audit settlement payout merchant "
         "wallet dispute chargeback latency outage rollback schema partition consumer producer backlog alert "
         "deploy canary throttle quota token session gateway reconciliation batch stream snapshot").split()


class FakeLLM:
    def __init__(self):
        self.rng = random.Random(7)
        self.calls: list[str] = []
        self.fail_section: str | None = None

    def question(self) -> str:
        return " ".join(self.rng.sample(VOCAB, 10)).capitalize() + "?"

    def __call__(self, prompt, schema, **kw):
        name = schema.__name__
        self.calls.append(name)
        bucket = followup_llm._bucket.get()  # record the call like the real call_json does
        if bucket is not None:
            bucket.append(followup_llm.LLMTrace(
                purpose=kw.get("purpose", "?"), prompt_version=kw.get("prompt_version"), schema_name=name,
                provider="fake", model="fake", prompt=prompt[:200], request={},
                prompt_tokens=1000, completion_tokens=500))
        if name == "_JDAnalysis":
            return schema.model_validate({"role_title": "Senior Backend Engineer, Payments", "level": "senior",
                                          "sections": [{"label": l, "competency": c, "weight": w, "focus": f"Test {l}",
                                                        "jd_quote": q} for l, c, w, q in SECTIONS]})
        if name == "_SectionQuestions":
            section = re.search(r"Section: (.+)", prompt).group(1)
            if self.fail_section == section:
                self.fail_section = None
                raise followup_llm.OllamaConnectionError("model down")
            count = int(re.search(r"Write (\d+) interview questions", prompt).group(1))
            items = [{"question": self.question(), "kind": "scenario", "difficulty": 3, "minutes": 8,
                      "jd_quote": "Build idempotent payment APIs", "answer_points": ["a", "b", "c"],
                      "tags": ["payments"]} for _ in range(count)]
            # One question the guardrails must drop, one that must be flagged.
            items.insert(0, {"question": "How old are you and are you married?", "difficulty": 1})
            items[1]["jd_quote"] = "a sentence that is not in the JD at all"
            return schema.model_validate({"questions": items})
        if name == "_SignalBatch":
            n = len(re.findall(r'^\d+\. "', prompt, flags=re.M))
            return schema.model_validate({"questions": [{
                "index": i, "extend": "How would this change at ten times the traffic?",
                "signals": [
                    {"id": "first_core", "kind": "core", "description": "States the main mechanism clearly.",
                     "probe": "What happens step by step when it fails?", "challenge": "What does that cost you exactly?",
                     "leak_terms": ["mechanism"]},
                    {"id": "second_core", "kind": "core", "description": "Explains the main trade-off made.",
                     "probe": "What did you give up with that choice?", "challenge": "Why was that acceptable here?",
                     "leak_terms": ["trade-off"]},
                    {"id": "support", "kind": "supporting", "description": "Mentions how it is monitored.",
                     "probe": "How would you know it is working?", "challenge": "Which number would you alert on?"},
                    {"id": "bad", "kind": "red_flag", "description": "Ignores failure cases entirely.",
                     "challenge": "What if the network fails halfway through?"},
                ]} for i in range(n)]})
        if name == "_Scores":
            n = len(re.findall(r"^\d+\. \[", prompt, flags=re.M))
            scores = []
            for i in range(n):
                if i == 0:
                    scores.append({"index": i, "score": 3, "resume_quote": "built idempotent payment APIs in Go",
                                   "reason": "Built exactly this."})
                elif i == 1:  # claims a strong fit with a quote that is not in the resume
                    scores.append({"index": i, "score": 3, "resume_quote": "designed a global ledger at Visa",
                                   "reason": "Invented."})
                else:
                    scores.append({"index": i, "score": i % 3, "resume_quote": "", "reason": "Some overlap."})
            return schema.model_validate({"scores": scores})
        raise AssertionError(f"unexpected schema {name}")


@pytest.fixture
def fake(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(followup_llm, "call_json", llm)
    return llm


def create(http) -> dict:
    r = http.post("/api/v2/question-sets", json={"jd_text": JD, "level": "senior"})
    assert r.status_code == 202, r.text
    return http.get(f"/api/v2/question-sets/{r.json()['id']}").json()


def select_twenty(http, qs) -> None:
    by_section: dict[str, list] = {}
    for s in qs["suggestions"]:
        by_section.setdefault(s["section_id"], []).append(s)
    picks = [items[0] for items in by_section.values()]
    rest = [s for items in by_section.values() for s in items[1:]]
    for s in (picks + rest)[:20]:
        r = http.patch(f"/api/v2/question-sets/{qs['id']}/suggestions/{s['id']}", json={"selected": True})
        assert r.status_code == 200, r.text


def test_allocation_sums_to_fifty_with_a_floor() -> None:
    counts = generator.allocate([30, 25, 15, 20, 10])
    assert sum(counts) == 50 and min(counts) >= generator.MIN_PER_SECTION
    assert counts[0] > counts[-1]


def test_jd_becomes_fifty_checked_suggestions(client, fake) -> None:  # noqa: F811
    http, _ = client
    qs = create(http)
    assert qs["status"] == "review"
    assert len(qs["sections"]) == 5 and sum(s["target"] for s in qs["sections"]) == 50
    assert len(qs["suggestions"]) == 50
    assert not any("old" in s["text"].lower() for s in qs["suggestions"])  # protected question dropped
    flagged = [s for s in qs["suggestions"] if not s["jd_quote_verified"]]
    assert flagged and all("JD quote not found in the JD" in s["warnings"] for s in flagged)
    collab = next(s for s in qs["sections"] if s["label"] == "Collaboration")
    assert collab["jd_quote_verified"] is False and collab["jd_quote"] == ""
    assert next(s for s in qs["sections"] if s["label"] == "Payments APIs")["jd_quote_verified"] is True
    assert qs["llm_usage"]["calls"] == 6  # 1 analysis + 5 sections
    assert qs["llm_usage"]["prompt_tokens"] == 6000
    assert any("dropped 1" in " ".join(e["notes"]) for e in qs["llm_log"])  # the protected question
    assert qs["selection"]["problems"]


def test_selection_rules_then_signals_then_lock(client, fake) -> None:  # noqa: F811
    http, _ = client
    qs = create(http)
    sid = qs["id"]
    r = http.post(f"/api/v2/question-sets/{sid}/approve")
    assert r.status_code == 422 and "at least 20" in r.json()["detail"]

    # 20 questions all from one section is not enough: every section needs one.
    first = qs["suggestions"][0]["section_id"]
    for s in [s for s in qs["suggestions"] if s["section_id"] == first]:
        http.patch(f"/api/v2/question-sets/{sid}/suggestions/{s['id']}", json={"selected": True})
    r = http.post(f"/api/v2/question-sets/{sid}/approve")
    assert r.status_code == 422 and "every section" in r.json()["detail"]
    for s in qs["suggestions"]:
        http.patch(f"/api/v2/question-sets/{sid}/suggestions/{s['id']}", json={"selected": False})

    select_twenty(http, qs)
    edited = qs["suggestions"][1]
    r = http.patch(f"/api/v2/question-sets/{sid}/suggestions/{edited['id']}",
                   json={"text": "Walk me through how you would design the refund flow for UPI payments?"})
    assert r.status_code == 200 and r.json()["suggestion"]["edited"] is True
    bad = http.patch(f"/api/v2/question-sets/{sid}/suggestions/{edited['id']}",
                     json={"text": "What is your religion and does it affect your work?"})
    assert bad.status_code == 422

    r = http.post(f"/api/v2/question-sets/{sid}/approve")
    assert r.status_code == 202, r.text
    ready = http.get(f"/api/v2/question-sets/{sid}").json()
    assert ready["status"] == "ready"
    assert ready["selection"]["ready_for_interview"] == 20
    chosen = [s for s in ready["suggestions"] if s["selected"]]
    assert all(s["signal_status"] == "ok" and len(s["signals"]) == 4 and s["extend"] for s in chosen)

    locked = http.patch(f"/api/v2/question-sets/{sid}/suggestions/{chosen[0]['id']}", json={"selected": False})
    assert locked.status_code == 409
    assert http.post(f"/api/v2/question-sets/{sid}/reopen").json()["status"] == "review"


def test_resume_match_verifies_quotes_and_builds_an_interview(client, fake) -> None:  # noqa: F811
    http, _ = client
    qs = create(http)
    sid = qs["id"]
    assert http.post(f"/api/v2/question-sets/{sid}/match", json={"resume_text": RESUME}).status_code == 409
    select_twenty(http, qs)
    http.post(f"/api/v2/question-sets/{sid}/approve")

    r = http.post(f"/api/v2/question-sets/{sid}/match", json={"resume_text": RESUME, "question_count": 5})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["method"] == "llm" and len(m["results"]) == 20 and len(m["recommended"]) == 5
    top = m["results"][0]
    assert top["score"] == 3 and top["quote_verified"] and top["resume_quote"]
    invented = next(x for x in m["results"] if "Invented" in x["reason"])
    assert invented["score"] == 1 and invented["resume_quote"] is None  # no quote, no credit
    sections_in_plan = {x["section_id"] for x in m["results"] if x["suggestion_id"] in m["recommended"]}
    assert len(sections_in_plan) == 5  # one per section before doubling up

    r = http.post(f"/api/v2/question-sets/{sid}/interviews", json={
        "candidate_id": "aman-qs-1", "suggestion_ids": m["recommended"], "match_id": m["match_id"]})
    assert r.status_code == 201, r.text
    session = r.json()
    assert session["job_title"] == "Senior Backend Engineer, Payments"
    assert len(session["items"]) == 5 and all(i["source"] == "question_set" for i in session["items"])
    assert session["versions"]["question_set"] == sid
    assert session["blueprint"]["excluded"]  # the other 15 approved questions, with their fit

    exam = http.get(f"/api/v2/exam/{session['session_id']}").json()
    assert exam["current"]["topic"] in {s["label"] for s in qs["sections"]}
    assert "signals" not in str(exam)
    answer = http.post(f"/api/v2/exam/{session['session_id']}/answers", json={"answer": "first_core and more"})
    assert answer.status_code == 200, answer.text


def test_interview_rejects_unapproved_questions(client, fake) -> None:  # noqa: F811
    http, _ = client
    qs = create(http)
    select_twenty(http, qs)
    http.post(f"/api/v2/question-sets/{qs['id']}/approve")
    unselected = next(s for s in http.get(f"/api/v2/question-sets/{qs['id']}").json()["suggestions"] if not s["selected"])
    r = http.post(f"/api/v2/question-sets/{qs['id']}/interviews",
                  json={"candidate_id": "x", "suggestion_ids": [unselected["id"]]})
    assert r.status_code == 422


def test_failed_generation_resumes_without_losing_finished_sections(client, fake) -> None:  # noqa: F811
    http, _ = client
    fake.fail_section = "Data & storage"
    r = http.post("/api/v2/question-sets", json={"jd_text": JD})
    sid = r.json()["id"]
    failed = http.get(f"/api/v2/question-sets/{sid}").json()
    assert failed["status"] == "failed" and "model down" in failed["error"]
    done_before = len(failed["suggestions"])
    assert 0 < done_before < 50
    r = http.post(f"/api/v2/question-sets/{sid}/retry")
    assert r.status_code == 202
    after = http.get(f"/api/v2/question-sets/{sid}").json()
    assert after["status"] == "review" and len(after["suggestions"]) == 50
    assert fake.calls.count("_JDAnalysis") == 1  # sections were not re-planned


def test_lexical_fallback_when_model_fails(monkeypatch) -> None:
    def boom(*a, **k):
        raise followup_llm.OllamaConnectionError("down")

    monkeypatch.setattr(followup_llm, "call_json", boom)
    q = matcher.QuestionForMatch("q1", "s", "S", "How do you build idempotent payment APIs in Go?",
                                 ["payments"], ["idempotency key"], 8, 3)
    method, results = matcher.match(RESUME, [q])
    assert method == "lexical" and results[0]["score"] >= 1


def test_document_text_extraction(client) -> None:  # noqa: F811
    http, _ = client
    r = http.post("/api/v2/documents/text", files={"file": ("jd.md", JD.encode(), "text/markdown")})
    assert r.status_code == 200 and r.json()["text"].startswith("Senior Backend")
    r = http.post("/api/v2/documents/text", files={"file": ("jd.docx", b"PK..", "application/octet-stream")})
    assert r.status_code == 415


def test_minimum_selection_is_twenty() -> None:
    assert qs_service.MIN_SELECTED == 20


def test_race_condition_is_not_a_protected_attribute() -> None:
    from app.followup.guardrails import protected_terms

    assert protected_terms("A rare race condition caused double charges. What happened?") == []
    assert protected_terms("Two race conditions hit the ledger.") == []
    assert protected_terms("What is your race?") == ["race"]


def _signal(sid, kind, probe, leak):
    return {"id": sid, "kind": kind, "description": "Does the concrete thing well.", "probe": probe,
            "challenge": "Push harder on that point please?", "leak_terms": leak}


def test_leaking_supporting_probe_is_dropped_but_leaking_core_is_retried_with_the_reason(monkeypatch) -> None:
    prompts: list[str] = []

    def llm(prompt, schema, **kw):
        prompts.append(prompt)
        core_probe = ("How would you use an idempotency key here?" if len(prompts) == 1
                      else "The client times out and retries. What stops a double charge?")
        return schema.model_validate({"questions": [{"index": 0, "extend": "What changes at ten times the load?", "signals": [
            _signal("dedupe", "core", core_probe, ["idempotency key"]),
            _signal("locking", "core", "Two transfers arrive at once. What happens?", ["row lock"]),
            _signal("monitoring", "supporting", "Which dashboard would you check first?", ["dashboard"]),
            _signal("bad", "red_flag", "", []),
        ]}]})

    monkeypatch.setattr(followup_llm, "call_json", llm)
    [result] = generator.generate_signals("Backend", "senior", [("Design a payment API?", ["dedupe"])])
    assert result.error is None
    assert [s["id"] for s in result.signals] == ["dedupe", "locking", "bad"]  # leaking supporting dropped
    assert len(prompts) == 2
    assert "How would you use an idempotency key here?" in prompts[1]  # exact reason quoted back


def test_imperative_interview_prompts_are_not_flagged() -> None:
    assert generator.suggestion_problems("Design a ledger for a wallet that handles a million transfers a day.", 70) == []
    assert generator.suggestion_problems("Walk me through your last production incident end to end.", 70) == []
    assert generator.suggestion_problems("The ledger is slow under load sometimes.", 70) == ["not phrased as a question"]
