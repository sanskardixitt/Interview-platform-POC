"""Deterministic follow-up policy: code decides, the LLM only phrases.

Given the question's signals and what has been observed so far, pick the next
move. The rules come straight from the design brief:

    signal missing            -> PROBE      (core signals first)
    present but shallow       -> CHALLENGE
    red flag observed         -> CHALLENGE
    everything covered        -> EXTEND     (once)
    budget used / nothing left-> END

Every candidate for the same question goes through the same rules with the same
follow-up budget, which keeps interviews comparable and makes the behaviour
testable without an LLM.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.followup.bank import Signal

SignalStatus = Literal["absent", "partial", "present"]
Elicited = Literal["unprompted", "prompted"]
Action = Literal["probe", "challenge", "extend", "end"]

POLICY_VERSION = "followup-policy-v1"
_RANK: dict[str, int] = {"absent": 0, "partial": 1, "present": 2}


@dataclass(frozen=True)
class SignalState:
    status: SignalStatus = "absent"
    quote: str | None = None
    # Set once the signal reaches "present": did the candidate get there alone,
    # or only after a follow-up targeted it? Prompted evidence caps the score.
    elicited: Elicited | None = None


@dataclass(frozen=True)
class AskedFollowUp:
    action: Action
    signal_id: str | None


@dataclass(frozen=True)
class Decision:
    action: Action
    signal_id: str | None
    template: str | None
    reason: str


def merge_observation(
    previous: SignalState | None,
    observed: SignalStatus,
    quote: str | None,
    *,
    already_targeted: bool,
) -> SignalState:
    """Fold one verified observation into the running state.

    Status only ever moves up (absent -> partial -> present), so one vague later
    answer cannot erase evidence the candidate already gave.

    ``already_targeted`` means any follow-up so far (this turn or earlier) aimed
    at this signal. Evidence that shows up after that is "prompted", even if it
    arrives a turn late.
    """
    previous = previous or SignalState()
    if _RANK[observed] <= _RANK[previous.status]:
        return previous
    elicited = previous.elicited
    if observed == "present":
        elicited = "prompted" if already_targeted else "unprompted"
    return SignalState(status=observed, quote=quote, elicited=elicited)


def decide(
    signals: Sequence[Signal],
    state: Mapping[str, SignalState],
    asked: Sequence[AskedFollowUp],
    *,
    max_followups: int,
    extend_prompt: str | None,
) -> Decision:
    if len(asked) >= max_followups:
        return Decision("end", None, None, f"Follow-up budget of {max_followups} used.")

    targeted = {item.signal_id for item in asked if item.signal_id}

    def status(signal: Signal) -> str:
        return state.get(signal.id, SignalState()).status

    def open_signals(kind: str, wanted: str) -> list[Signal]:
        return [
            s for s in signals
            if s.kind == kind and s.id not in targeted and status(s) == wanted
        ]

    rules: list[tuple[str, str, str, str]] = [
        ("core", "absent", "probe", "Core signal '{id}' is missing, so probe for it."),
        ("core", "partial", "challenge", "Core signal '{id}' is only partly shown, so challenge it."),
        ("red_flag", "present", "challenge", "Red flag '{id}' was observed, so challenge it."),
        ("supporting", "absent", "probe", "Supporting signal '{id}' is missing, so probe for it."),
        ("supporting", "partial", "challenge", "Supporting signal '{id}' is only partly shown, so challenge it."),
    ]
    for kind, wanted, action, reason in rules:
        matches = open_signals(kind, wanted)
        if matches:
            signal = matches[0]
            template = signal.probe if action == "probe" else signal.challenge
            return Decision(action, signal.id, template, reason.format(id=signal.id))

    expected = [s for s in signals if s.kind != "red_flag"]
    all_covered = all(status(s) == "present" for s in expected)
    already_extended = any(item.action == "extend" for item in asked)
    if all_covered and extend_prompt and not already_extended:
        return Decision(
            "extend", None, extend_prompt,
            "All expected signals are covered, so extend the question.",
        )
    if all_covered:
        return Decision("end", None, None, "All expected signals are covered.")
    return Decision(
        "end", None, None,
        "Every remaining gap has already been followed up once.",
    )
