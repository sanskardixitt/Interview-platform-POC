from app.followup.bank import get_bank
from app.followup.generation import GenerationRejected, ResumeProbe
from app.followup.planner import plan_interview

BANK = get_bank()
JOB = BANK.jobs["senior-backend-fintech"]
TEMPLATE = BANK.resume_templates["metric-improvement"]


def fake_probe(resume, template):
    return ResumeProbe(template.template_id, template.version, "24 hours to 15 minutes",
                       "You cut the delay to 15 minutes. What was the bottleneck?", list(template.signals))


def failing_probe(resume, template):
    raise GenerationRejected("claim not found")


def plan(**kwargs):
    kwargs.setdefault("resume_text", "resume")
    kwargs.setdefault("resume_probe_fn", fake_probe)
    return plan_interview(BANK, JOB, jd_text=JOB.jd_text(), **kwargs)


def test_blueprint_follows_job_competencies_and_skips_observed() -> None:
    blueprint = plan()
    assert [i.competency for i in blueprint.items] == [
        "system_design_tradeoffs", "backend_engineering", "ownership_impact",
    ]
    assert blueprint.observed_competencies == ["communication"]
    assert blueprint.items[0].family_id == "payment-ledger"
    assert blueprint.items[2].source == "resume_template"


def test_every_exclusion_is_explained() -> None:
    reasons = {e["ref"]: e["reason"] for e in plan().excluded}
    assert "retired" in reasons["rate-limiter@v1"] and "Leaked" in reasons["rate-limiter@v1"]
    assert "difficulty 2 outside 3-4" == reasons["url-shortener@v1"]


def test_least_used_variant_is_chosen() -> None:
    item = plan(variant_usage={"payment-ledger/a": 3, "payment-ledger/b": 1}).items[0]
    assert item.variant_id == "b"
    assert item.question_text == BANK.questions["payment-ledger"].variants[1].prompt


def test_questions_already_seen_by_candidate_are_excluded_and_gap_is_reported() -> None:
    blueprint = plan(seen_by_candidate={"payment-ledger"})
    assert blueprint.items[0].competency == "backend_engineering"
    assert any("Gap: no eligible bank question for system_design_tradeoffs" in n for n in blueprint.notes)


def test_resume_probe_failure_falls_back_to_bank_with_note() -> None:
    blueprint = plan(resume_probe_fn=failing_probe)
    ownership = blueprint.items[2]
    assert (ownership.source, ownership.family_id) == ("bank", "incident-ownership")
    assert any("Resume probe" in n for n in blueprint.notes)


def test_no_resume_uses_bank_question() -> None:
    blueprint = plan(resume_text=None)
    assert blueprint.items[2].family_id == "incident-ownership"
    assert any("No resume" in n for n in blueprint.notes)
