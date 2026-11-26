"""Content CI: every bank file must load and cross-reference correctly."""

import json
import shutil
from pathlib import Path

import pytest

from app.followup.bank import BANK_DIR, load_bank
from app.followup.guardrails import leaked_terms, protected_terms


def test_bank_loads_and_has_sample_content() -> None:
    bank = load_bank()
    assert "senior-backend-fintech" in bank.jobs
    assert {"payment-ledger", "webhook-consumer", "incident-ownership"} <= set(bank.questions)
    assert "metric-improvement" in bank.resume_templates


def test_every_reviewed_prompt_is_clean() -> None:
    bank = load_bank()
    for family in bank.questions.values():
        for variant in family.variants:
            assert not protected_terms(variant.prompt), family.family_id
        for signal in family.signals:
            # A probe must never hand the candidate the answer it is probing for.
            assert not leaked_terms(signal.probe, signal.leak_terms), (family.family_id, signal.id)
            assert not protected_terms(signal.probe + " " + signal.challenge), signal.id


@pytest.fixture
def bank_copy(tmp_path: Path) -> Path:
    target = tmp_path / "question_bank"
    shutil.copytree(BANK_DIR, target)
    return target


def _edit(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_unknown_competency_is_rejected(bank_copy: Path) -> None:
    _edit(bank_copy / "questions" / "payment-ledger.json", lambda d: d.update(competency="nope"))
    with pytest.raises(ValueError, match="unknown competencies"):
        load_bank(bank_copy)


def test_question_needs_two_core_signals(bank_copy: Path) -> None:
    def keep_one_core(data):
        data["signals"] = [s for s in data["signals"] if s["kind"] != "core"][:1] + [
            next(s for s in data["signals"] if s["kind"] == "core")
        ]
    _edit(bank_copy / "questions" / "payment-ledger.json", keep_one_core)
    with pytest.raises(ValueError, match="2 core signals"):
        load_bank(bank_copy)


def test_job_weights_must_sum_to_100(bank_copy: Path) -> None:
    _edit(bank_copy / "jobs" / "senior-backend-fintech.json",
          lambda d: d["competencies"][0].update(weight=50))
    with pytest.raises(ValueError, match="sum to 100"):
        load_bank(bank_copy)


def test_retired_question_needs_reason(bank_copy: Path) -> None:
    _edit(bank_copy / "questions" / "rate-limiter.json", lambda d: d.pop("retired_reason"))
    with pytest.raises(ValueError, match="retired_reason"):
        load_bank(bank_copy)


def test_file_name_must_match_family_id(bank_copy: Path) -> None:
    (bank_copy / "questions" / "payment-ledger.json").rename(bank_copy / "questions" / "ledger.json")
    with pytest.raises(ValueError, match="must match family_id"):
        load_bank(bank_copy)
