"""The follow-up policy is the contract of the design: test every rule."""

import pytest

from app.followup.bank import Signal, get_bank
from app.followup.policy import AskedFollowUp, SignalState, decide, merge_observation

LEDGER = get_bank().questions["payment-ledger"]
SIGNALS = LEDGER.signals
CORE = [s.id for s in SIGNALS if s.kind == "core"]


def state(**statuses: str) -> dict[str, SignalState]:
    return {sid: SignalState(status) for sid, status in statuses.items()}


def run(st: dict, asked: list[AskedFollowUp] | None = None, max_followups: int = 3):
    return decide(SIGNALS, st, asked or [], max_followups=max_followups, extend_prompt=LEDGER.extend)


def all_expected_present() -> dict[str, SignalState]:
    return state(**{s.id: "present" for s in SIGNALS if s.kind != "red_flag"})


def test_missing_core_signal_is_probed_first_in_bank_order() -> None:
    decision = run(state(immutable_ledger="present"))
    assert decision.action == "probe"
    assert decision.signal_id == "consistency_over_latency"
    assert decision.template == SIGNALS[1].probe


def test_doc_example_idempotency_missing_triggers_probe() -> None:
    decision = run(state(immutable_ledger="present", consistency_over_latency="present"))
    assert (decision.action, decision.signal_id) == ("probe", "idempotent_retries")


def test_partial_core_signal_is_challenged_with_challenge_template() -> None:
    st = state(immutable_ledger="present", consistency_over_latency="partial", idempotent_retries="present")
    decision = run(st)
    assert (decision.action, decision.signal_id) == ("challenge", "consistency_over_latency")
    assert decision.template == SIGNALS[1].challenge


def test_missing_core_beats_partial_core_and_red_flag() -> None:
    st = state(
        immutable_ledger="partial",
        idempotent_retries="absent",
        cached_balance_without_invalidation="present",
    )
    assert run(st).signal_id == "consistency_over_latency"


def test_red_flag_is_challenged_once_core_is_handled() -> None:
    st = {**all_expected_present(), "cached_balance_without_invalidation": SignalState("present")}
    decision = run(st)
    assert (decision.action, decision.signal_id) == ("challenge", "cached_balance_without_invalidation")


def test_supporting_signal_probed_after_core_is_covered() -> None:
    st = state(**{sid: "present" for sid in CORE})
    assert (run(st).action, run(st).signal_id) == ("probe", "primary_failure")


def test_everything_covered_extends_once_then_ends() -> None:
    first = run(all_expected_present())
    assert first.action == "extend"
    assert first.template == LEDGER.extend
    second = run(all_expected_present(), [AskedFollowUp("extend", None)])
    assert second.action == "end"
    assert "covered" in second.reason


def test_a_signal_is_never_targeted_twice() -> None:
    asked = [AskedFollowUp("probe", sid) for sid in CORE]
    decision = run(state(), asked, max_followups=10)
    assert decision.signal_id == "primary_failure"


def test_budget_ends_the_question_regardless_of_gaps() -> None:
    asked = [AskedFollowUp("probe", sid) for sid in CORE]
    decision = run(state(), asked, max_followups=3)
    assert decision.action == "end"
    assert "budget" in decision.reason


def test_unrecovered_gaps_end_without_extension() -> None:
    signal_ids = [s.id for s in SIGNALS if s.kind != "red_flag"]
    asked = [AskedFollowUp("probe", sid) for sid in signal_ids]
    decision = run(state(), asked, max_followups=10)
    assert decision.action == "end"
    assert "already been followed up" in decision.reason


def test_zero_budget_never_asks_follow_ups() -> None:
    assert run(state(), max_followups=0).action == "end"


@pytest.mark.parametrize(
    ("previous", "observed", "targeted", "expected_status", "expected_elicited"),
    [
        (None, "present", False, "present", "unprompted"),
        (None, "present", True, "present", "prompted"),
        (SignalState("partial"), "present", True, "present", "prompted"),
        (SignalState("present", "q", "unprompted"), "absent", False, "present", "unprompted"),
        (SignalState("present", "q", "unprompted"), "partial", True, "present", "unprompted"),
        (None, "partial", False, "partial", None),
    ],
)
def test_merge_only_moves_up_and_records_how_evidence_was_elicited(
    previous, observed, targeted, expected_status, expected_elicited
) -> None:
    merged = merge_observation(previous, observed, "quote text", already_targeted=targeted)
    assert merged.status == expected_status
    assert merged.elicited == expected_elicited


def test_policy_is_deterministic() -> None:
    st = state(immutable_ledger="partial")
    assert {run(st) for _ in range(20)} == {run(st)}


def test_non_red_flag_signal_requires_a_probe() -> None:
    with pytest.raises(ValueError):
        Signal(id="core_thing", kind="core", description="A core signal here.", probe="", challenge="Long enough challenge?")
