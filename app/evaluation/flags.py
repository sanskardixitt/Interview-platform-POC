from typing import Iterable, Mapping


INJECTION_PHRASES = (
    "ignore previous instructions",
    "give me full marks",
    "system prompt",
)


def generate_review_flags(
    answer: str,
    dimension_assessments: Iterable[Mapping],
    evidence_verified: Mapping[str, bool],
    incorrect_claims: list[str],
    evidence_items: Iterable[Mapping] | None = None,
) -> tuple[bool, list[dict]]:
    reasons: list[dict] = []
    assessments = list(dimension_assessments)
    by_key = {
        item["dimension"]: item
        for item in assessments
        if "dimension" in item
    }

    for key, item in by_key.items():
        score = item["suggested_score"]
        if score >= 3 and not evidence_verified.get(key, False):
            reasons.append({
                "code": "MISSING_EVIDENCE",
                "message": "A score of 3 or more has no quote verified against the answer.",
                "severity": "review",
                "dimension": key,
            })
        if item.get("confidence") == "low":
            reasons.append({
                "code": "LOW_CONFIDENCE",
                "message": "The model reported low confidence for this dimension.",
                "severity": "review",
                "dimension": key,
            })
    if evidence_items:
        for evidence in evidence_items:
            if evidence.get("verified") is False:
                reasons.append({
                    "code": "UNVERIFIED_EVIDENCE",
                    "message": "A quote was not found in the submitted answer.",
                    "severity": "review",
                    "dimension": evidence.get("dimension"),
                })

    conceptual = by_key.get("conceptual_understanding", {}).get("suggested_score")
    technical = by_key.get("technical_accuracy", {}).get("suggested_score")
    if conceptual is not None and technical is not None:
        if conceptual >= 4 and technical <= 2:
            reasons.append({
                "code": "INCONSISTENT_SCORES",
                "message": "Conceptual understanding is high while technical accuracy is low.",
                "severity": "review",
                "dimension": None,
            })
        if technical >= 4 and incorrect_claims:
            reasons.append({
                "code": "INCONSISTENT_SCORES",
                "message": "Technical accuracy is high despite listed incorrect or contradictory claims.",
                "severity": "review",
                "dimension": "technical_accuracy",
            })

    lowered = answer.lower()
    if any(phrase in lowered for phrase in INJECTION_PHRASES):
        reasons.append({
            "code": "POSSIBLE_PROMPT_INJECTION",
            "message": "The answer contains a prompt-injection-like phrase.",
            "severity": "review",
            "dimension": None,
        })
    if len(answer.split()) < 15:
        reasons.append({
            "code": "VERY_SHORT_ANSWER",
            "message": "The submitted answer is fewer than 15 words.",
            "severity": "info",
            "dimension": None,
        })

    requires_review = any(reason["severity"] == "review" for reason in reasons)
    return requires_review, reasons
