import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.evaluation.service import evaluate
DATASET = ROOT / "evaluation_dataset" / "samples.json"
OUTPUT = ROOT / "benchmark_results"


def main() -> None:
    if os.getenv("RUN_LIVE") != "1":
        print("Benchmark skipped. Set RUN_LIVE=1 to call Ollama; no live evaluation ran.")
        return
    samples = json.loads(DATASET.read_text(encoding="utf-8"))
    question = {
        "question_id": "benchmark-question",
        "text": "How would you design database indexing?",
        "category": "Technical",
        "difficulty": "Medium",
        "relevant_skill": "Database indexing",
        "expected_answer_topics": ["Index trade-offs", "Query plans"],
    }
    from app.evaluation.rubric import load_rubric
    rubric = load_rubric()
    results = []
    for sample in samples:
        model_eval, evidence, result = evaluate(question, rubric, sample["answer"])
        results.append({
            "case_type": sample["case_type"],
            "draft_expected_final_range": sample["draft_expected_final_range"],
            "human_scores": sample["human_scores"],
            "final_score": str(result["final_score"]),
            "dimension_scores": {
                item.dimension: item.suggested_score
                for item in model_eval.dimension_assessments
            },
            "requires_human_review": result["requires_human_review"],
            "review_reasons": result["review_reasons"],
        })
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    markdown = ["# Evaluation Benchmark", "", "Draft agent estimates are not verified ground truth.", ""]
    for row in results:
        markdown.append(
            f"- `{row['case_type']}`: {row['final_score']}/100; "
            f"human review: {'yes' if row['requires_human_review'] else 'no'}"
        )
    (OUTPUT / "summary.md").write_text("\n".join(markdown), encoding="utf-8")
    print(f"Wrote {OUTPUT / 'results.json'}")


if __name__ == "__main__":
    main()
