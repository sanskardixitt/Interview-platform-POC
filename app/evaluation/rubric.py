import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db_models import EvaluationRubric, RubricDimension

RUBRIC_PATH = Path(__file__).resolve().parents[2] / "rubrics" / "default_rubric_v1.json"
CATEGORIES = {"Technical", "Behavioral", "Situational"}


def load_rubric(path: Path | None = None) -> dict[str, Any]:
    with (path or RUBRIC_PATH).open("r", encoding="utf-8") as handle:
        rubric = json.load(handle)
    dimensions = rubric.get("dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        raise ValueError("Rubric must contain dimensions.")
    weights: list[int] = []
    keys: set[str] = set()
    for dimension in dimensions:
        key = dimension.get("key")
        if not isinstance(key, str) or not key:
            raise ValueError("Every rubric dimension needs a key.")
        if key in keys:
            raise ValueError(f"Duplicate rubric dimension key: {key}")
        keys.add(key)
        weight = dimension.get("weight")
        if not isinstance(weight, int) or isinstance(weight, bool):
            raise ValueError(f"Weight for {key} must be an integer.")
        weights.append(weight)
        anchors = dimension.get("scale_anchors")
        if not isinstance(anchors, dict) or set(map(str, range(1, 6))) != set(anchors):
            raise ValueError(f"Dimension {key} needs all scale anchors 1 through 5.")
        guidance = dimension.get("category_guidance")
        if not isinstance(guidance, dict) or not CATEGORIES.issubset(guidance):
            raise ValueError(f"Dimension {key} needs Technical, Behavioral, and Situational guidance.")
    if sum(weights) != 100:
        raise ValueError("Rubric weights must sum to exactly 100.")
    return rubric


def seed_rubric(db: Session) -> EvaluationRubric:
    rubric_data = load_rubric()
    existing = db.query(EvaluationRubric).filter_by(
        name=rubric_data["name"], version=rubric_data["version"]
    ).first()
    if existing:
        existing_dimensions = {
            row.key: row.weight
            for row in db.query(RubricDimension).filter_by(rubric_id=existing.id).all()
        }
        configured = {
            dimension["key"]: dimension["weight"]
            for dimension in rubric_data["dimensions"]
        }
        if existing_dimensions != configured:
            raise RuntimeError("Stored rubric weights differ from default_rubric_v1.json.")
        existing.is_active = True
        db.commit()
        return existing

    rubric = EvaluationRubric(
        name=rubric_data["name"],
        version=rubric_data["version"],
        is_active=True,
    )
    db.add(rubric)
    db.flush()
    for position, dimension in enumerate(rubric_data["dimensions"], start=1):
        db.add(
            RubricDimension(
                rubric_id=rubric.id,
                key=dimension["key"],
                label=dimension["label"],
                weight=dimension["weight"],
                position=position,
                description=dimension["description"],
            )
        )
    db.commit()
    return rubric
