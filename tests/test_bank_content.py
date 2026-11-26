"""Content CI for the bank as a whole: every job can be planned, every prompt is clean."""

import pytest

from app.followup.bank import load_bank
from app.followup.guardrails import leaked_terms, protected_terms
from app.followup.planner import plan_interview

BANK = load_bank()


def never_called(resume, template):
    raise AssertionError("A fresh candidate without a resume must not trigger a resume probe.")


def fresh_plan(job_id: str):
    job = BANK.jobs[job_id]
    return plan_interview(
        BANK, job, jd_text=job.jd_text(), resume_text=None,
        usage={}, variant_usage={}, seen_by_candidate=set(), resume_probe_fn=never_called,
    )


@pytest.mark.parametrize("job_id", sorted(BANK.jobs))
def test_every_job_plans_a_gap_free_blueprint_for_a_fresh_candidate(job_id: str) -> None:
    job = BANK.jobs[job_id]
    assert job.jd_text().strip(), f"{job_id}: jd_file {job.jd_file} is missing or empty"

    blueprint = fresh_plan(job_id)
    assert not [n for n in blueprint.notes if n.startswith("Gap")], blueprint.notes

    tested = [c.competency for c in job.competencies if c.tested_through != "observed"]
    observed = [c.competency for c in job.competencies if c.tested_through == "observed"]
    assert [i.competency for i in blueprint.items] == tested
    assert blueprint.observed_competencies == observed
    for item in blueprint.items:
        family = BANK.questions[item.family_id]
        assert item.source == "bank"
        assert family.level == job.level and family.status == "approved"


def test_senior_backend_fintech_picks_are_pinned() -> None:
    """A live demo script depends on these exact picks."""
    picks = {i.competency: i.family_id for i in fresh_plan("senior-backend-fintech").items}
    assert picks["system_design_tradeoffs"] == "payment-ledger"
    assert picks["backend_engineering"] == "webhook-consumer"
    assert picks["ownership_impact"] == "incident-ownership"


@pytest.mark.parametrize("family_id", sorted(BANK.questions))
def test_every_family_is_clean(family_id: str) -> None:
    family = BANK.questions[family_id]
    for variant in family.variants:
        assert not protected_terms(variant.prompt), (family_id, variant.variant_id)
    assert not protected_terms(family.extend), family_id
    for signal in family.signals:
        assert not leaked_terms(signal.probe, signal.leak_terms), (family_id, signal.id)
        assert not protected_terms(signal.probe + " " + signal.challenge), (family_id, signal.id)
        if signal.kind == "red_flag":
            assert signal.probe == "", (family_id, signal.id)


