from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Mapping


def reject_mismatched_dimensions(scores: Mapping[str, int], weights: Mapping[str, int]) -> None:
    if set(scores) != set(weights):
        raise ValueError("Dimension scores and rubric weights must contain the same keys.")


def validate_weights(weights: Mapping[str, int]) -> None:
    if sum(weights.values()) != 100:
        raise ValueError("Rubric weights must sum to exactly 100.")
    for weight in weights.values():
        if not isinstance(weight, int) or isinstance(weight, bool):
            raise ValueError("Rubric weights must be integers.")


def weighted_points(dimension_score: int, weight: int) -> Decimal:
    if not 1 <= dimension_score <= 5:
        raise ValueError("Dimension scores must be from 1 to 5.")
    if not isinstance(weight, int) or isinstance(weight, bool):
        raise ValueError("Rubric weights must be integers.")
    result = Decimal(dimension_score) / Decimal(5) * Decimal(weight)
    return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_final_score(
    scores: Mapping[str, int], weights: Mapping[str, int]
) -> tuple[Decimal, dict[str, Decimal]]:
    reject_mismatched_dimensions(scores, weights)
    validate_weights(weights)
    points = {
        key: weighted_points(scores[key], weights[key])
        for key in weights
    }
    final = sum(points.values(), Decimal("0")).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return final, points
