"""Detector, phraser and generators with the LLM mocked out."""

import pytest

from app.followup import detector, generation, phraser
from app.followup.bank import get_bank
from app.followup.detector import _ModelDetection
from app.followup.generation import DraftBrief, GenerationRejected
from app.llm_service import OllamaConnectionError

BANK = get_bank()
LEDGER = BANK.questions["payment-ledger"]
TEMPLATE = BANK.resume_templates["metric-improvement"]
ANSWER = (
    "I would store every transfer as two ledger entries, a debit and a credit, in one "
    "Postgres transaction. Balances are derived from the entries."
)
TRANSCRIPT = [("interviewer", LEDGER.variants[0].prompt), ("candidate", ANSWER)]


def fake_call(result):
    def _call(prompt, schema, **kwargs):
        return schema.model_validate(result) if isinstance(result, dict) else result
    return _call


# ------------------------------------------------------------------ detector


def detection(**signals):
    return {"signals": [{"id": sid, **fields} for sid, fields in signals.items()]}


def test_verified_quote_keeps_status(monkeypatch) -> None:
    monkeypatch.setattr(detector, "call_json", fake_call(detection(
        immutable_ledger={"status": "present", "quote": "two ledger entries, a debit and a credit"},
    )))
    obs = {o.signal_id: o for o in detector.detect_signals("q", LEDGER.signals, TRANSCRIPT)}
    assert obs["immutable_ledger"].status == "present"
    assert obs["immutable_ledger"].verified is True


def test_invented_quote_is_downgraded_to_absent(monkeypatch) -> None:
    monkeypatch.setattr(detector, "call_json", fake_call(detection(
        idempotent_retries={"status": "present", "quote": "I use an idempotency key on every request"},
    )))
    obs = {o.signal_id: o for o in detector.detect_signals("q", LEDGER.signals, TRANSCRIPT)}
    assert obs["idempotent_retries"].status == "absent"
    assert obs["idempotent_retries"].model_status == "present"
    assert "not found" in obs["idempotent_retries"].rationale


def test_quote_from_interviewer_text_does_not_count(monkeypatch) -> None:
    interviewer_words = "walk me through your data model"
    monkeypatch.setattr(detector, "call_json", fake_call(detection(
        immutable_ledger={"status": "present", "quote": interviewer_words},
    )))
    obs = detector.detect_signals("q", LEDGER.signals, TRANSCRIPT)
    assert obs[0].status == "absent"


def test_signals_missing_from_model_output_are_absent(monkeypatch) -> None:
    monkeypatch.setattr(detector, "call_json", fake_call(detection()))
    obs = detector.detect_signals("q", LEDGER.signals, TRANSCRIPT)
    assert [o.status for o in obs] == ["absent"] * len(LEDGER.signals)


def test_detection_prompt_marks_candidate_text_untrusted() -> None:
    prompt = detector.build_detection_prompt("q", LEDGER.signals, TRANSCRIPT)
    assert "<candidate_answer>" in prompt and "untrusted" in prompt
    assert "RED FLAG" in prompt


WEBHOOK_ANSWER = (
    "I return 200 quickly and push the real work, updating the order, the email and the "
    "inventory call, onto a queue worker."
)


@pytest.mark.parametrize(
    ("quote", "ok"),
    [
        # Regression from the live quality run: a faithful quote with a clause skipped.
        ("return 200 quickly and push the real work onto a queue worker", True),
        ("push the real work onto a queue worker", True),
        ("I return 200 quickly and push the real work", True),  # contiguous, punctuation differs
        ("return 200 quickly and push the work onto a kafka worker", False),  # invented word
        ("onto a queue worker and return 200 quickly", False),  # reordered
        ("return 200 quickly then queue", False),  # too short / fragments under 3 words
        ("return 200 quickly and push the real work immediately onto a queue worker", False),
    ],
)
def test_elided_quote_accepts_only_faithful_quotes(quote, ok) -> None:
    assert detector.is_elided_quote(WEBHOOK_ANSWER, quote) is ok


def test_elided_quote_keeps_signal_present(monkeypatch) -> None:
    webhook = BANK.questions["webhook-consumer"]
    monkeypatch.setattr(detector, "call_json", fake_call(detection(
        ack_fast_process_async={"status": "present", "quote": "return 200 quickly and push the real work onto a queue worker"},
    )))
    obs = {o.signal_id: o for o in detector.detect_signals("q", webhook.signals, [("candidate", WEBHOOK_ANSWER)])}
    assert obs["ack_fast_process_async"].status == "present"
    assert obs["ack_fast_process_async"].match_type == "elided"


def test_model_detection_schema_rejects_unknown_status() -> None:
    with pytest.raises(ValueError):
        _ModelDetection.model_validate(detection(immutable_ledger={"status": "maybe"}))


# ------------------------------------------------------------------ phraser

IDEMPOTENCY = next(s for s in LEDGER.signals if s.id == "idempotent_retries")


def phrase(monkeypatch, result):
    monkeypatch.setattr(phraser, "call_json", fake_call(result) if not callable(result) else result)
    return phraser.phrase_followup(
        action="probe", template=IDEMPOTENCY.probe, signal=IDEMPOTENCY,
        last_answer=ANSWER, main_question=LEDGER.variants[0].prompt,
    )


def test_good_phrasing_is_used(monkeypatch) -> None:
    result = phrase(monkeypatch, {"question": "You said each transfer is one transaction. If the app times out and retries, what stops a double charge?"})
    assert result.source == "llm"


def test_phrasing_that_leaks_the_answer_falls_back_to_template(monkeypatch) -> None:
    result = phrase(monkeypatch, {"question": "Do you use an idempotency key for retries?"})
    assert result.source == "template"
    assert result.text == IDEMPOTENCY.probe
    assert "idempotency" in result.rejected_reason


def test_phrasing_with_protected_attribute_falls_back(monkeypatch) -> None:
    result = phrase(monkeypatch, {"question": "Given your age, how would you handle a retried transfer?"})
    assert result.source == "template"


def test_phrasing_model_error_falls_back(monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise OllamaConnectionError("down")
    result = phrase(monkeypatch, boom)
    assert result.source == "template"
    assert "OllamaConnectionError" in result.rejected_reason


# ------------------------------------------------------------------ generation

RESUME = "Senior engineer. Cut merchant settlement delay from 24 hours to 15 minutes by moving to Kafka."


def test_resume_probe_uses_template_signals_not_model_signals(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call({
        "claim_quote": "Cut merchant settlement delay from 24 hours to 15 minutes",
        "question": "You cut settlement delay from 24 hours to 15 minutes. What was the real bottleneck, and how did you handle duplicate events after the move?",
    }))
    probe = generation.generate_resume_probe(RESUME, TEMPLATE)
    assert [s.id for s in probe.signals] == [s.id for s in TEMPLATE.signals]


def test_resume_probe_rejects_claim_not_in_resume(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call({
        "claim_quote": "Led a team of 40 engineers across three countries",
        "question": "How did you lead 40 engineers?",
    }))
    with pytest.raises(GenerationRejected, match="not an exact quote"):
        generation.generate_resume_probe(RESUME, TEMPLATE)


def test_resume_probe_rejects_too_many_sub_questions(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call({
        "claim_quote": "Cut merchant settlement delay from 24 hours to 15 minutes",
        "question": "Why? How? What then?",
    }))
    with pytest.raises(GenerationRejected, match="too many sub-questions"):
        generation.generate_resume_probe(RESUME, TEMPLATE)


def test_resume_without_a_claim_is_rejected_not_invented(monkeypatch) -> None:
    """Regression from the live quality run: 'worked on APIs' was probed as if it were a metric."""
    monkeypatch.setattr(generation, "call_json", fake_call({"claim_quote": "", "question": ""}))
    with pytest.raises(GenerationRejected, match="no claim"):
        generation.generate_resume_probe("Worked on APIs in Python and Go.", TEMPLATE)


def test_metric_template_rejects_claim_without_a_number(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call({
        "claim_quote": "Worked on APIs in Python and Go",
        "question": "You worked on APIs in Python and Go. What was the main bottleneck?",
    }))
    with pytest.raises(GenerationRejected, match="no measurable number"):
        generation.generate_resume_probe("Worked on APIs in Python and Go.", TEMPLATE)


def draft(**overrides):
    base = {
        "family_id": "Idempotent Refunds",
        "tags": ["Refunds", "payments", "api"],
        "prompt": "Design the refund API for our payments platform so a merchant can refund part or all of a payment safely.",
        "signals": [
            {"id": "refund_ledger", "kind": "core", "description": "Records refunds as ledger entries linked to the payment.", "probe": "Where does a refund show up in your data model?", "challenge": "How do you prevent refunding more than was paid?", "leak_terms": ["ledger"]},
            {"id": "refund_retries", "kind": "core", "description": "Handles client retries without refunding twice.", "probe": "The merchant's call times out and they retry. What happens?", "challenge": "Where is the duplicate check enforced?", "leak_terms": ["idempotency"]},
            {"id": "provider_failure", "kind": "supporting", "description": "Explains what happens when the provider fails mid-refund.", "probe": "The provider is down when the refund is requested. Then what?", "challenge": "How do you reconcile later?", "leak_terms": []},
            {"id": "sync_provider_call", "kind": "red_flag", "description": "Calls the provider synchronously inside the DB transaction.", "probe": "", "challenge": "What happens to your database locks if the provider takes 30 seconds?", "leak_terms": []},
        ],
        "extend": "Finance wants partial refunds across currencies. What changes?",
    }
    base.update(overrides)
    return base


def test_bank_draft_is_always_a_draft_with_checks(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call(draft()))
    result = generation.draft_bank_question(DraftBrief(competency="system_design_tradeoffs"), BANK)
    assert result.family.status == "draft"
    assert result.family.family_id == "idempotent-refunds"
    checks = {c["check"]: c for c in result.checks}
    assert checks["sme_review"]["passed"] is False
    assert result.automated_checks_passed is True


def test_bank_draft_flags_near_duplicate(monkeypatch) -> None:
    monkeypatch.setattr(generation, "call_json", fake_call(draft(prompt=LEDGER.variants[0].prompt)))
    result = generation.draft_bank_question(DraftBrief(competency="system_design_tradeoffs"), BANK)
    checks = {c["check"]: c for c in result.checks}
    assert checks["near_duplicate"]["passed"] is False
    assert "payment-ledger/a" in checks["near_duplicate"]["detail"]
    assert result.automated_checks_passed is False


def test_bank_draft_flags_probe_that_leaks(monkeypatch) -> None:
    bad = draft()
    bad["signals"][1]["probe"] = "Do you use idempotency for retries?"
    monkeypatch.setattr(generation, "call_json", fake_call(bad))
    result = generation.draft_bank_question(DraftBrief(competency="system_design_tradeoffs"), BANK)
    assert {c["check"]: c["passed"] for c in result.checks}["probes_do_not_leak"] is False


def test_bank_draft_flags_main_question_that_names_expected_answers(monkeypatch) -> None:
    """Regression from the live run: the draft asked candidates to 'ensure it is idempotent'."""
    monkeypatch.setattr(generation, "call_json", fake_call(draft(
        prompt="Design a refund API. Describe how you ensure idempotency for retries and keep latency low.",
    )))
    result = generation.draft_bank_question(DraftBrief(competency="system_design_tradeoffs"), BANK)
    check = {c["check"]: c for c in result.checks}["prompt_does_not_leak"]
    assert check["passed"] is False
    assert "idempotency" in check["detail"]


def test_bank_draft_unknown_competency_rejected() -> None:
    with pytest.raises(GenerationRejected):
        generation.draft_bank_question(DraftBrief(competency="nope"), BANK)
