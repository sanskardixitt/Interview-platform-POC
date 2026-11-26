"""Content checks shared by follow-up phrasing and question generation."""

import re

# Questions must never touch protected attributes. Kept deliberately broad:
# a false positive only means falling back to the reviewed template.
PROTECTED_PATTERNS = [
    r"\bage\b", r"\bhow old\b", r"\bborn\b", r"\bmarried\b", r"\bmarital\b",
    r"\bpregnan", r"\bchildren\b", r"\bkids\b", r"\breligio", r"\bcaste\b",
    r"\bethnic", r"\brace\b(?!\s+conditions?\b)",r"\bnationality\b", r"\bgender\b", r"\bsexual",
    r"\bdisabilit", r"\bhealth condition", r"\bpolitical\b", r"\bunion member",
]
_PROTECTED = re.compile("|".join(PROTECTED_PATTERNS), re.IGNORECASE)


def protected_terms(text: str) -> list[str]:
    return sorted({match.group(0).lower() for match in _PROTECTED.finditer(text)})


def leaked_terms(text: str, leak_terms: list[str]) -> list[str]:
    lowered = text.lower()
    return [term for term in leak_terms if term.lower() in lowered]


def question_problems(
    text: str,
    *,
    leak_terms: list[str] | None = None,
    max_words: int = 45,
    max_questions: int = 2,
) -> list[str]:
    problems: list[str] = []
    words = len(text.split())
    if words == 0:
        return ["empty"]
    if words > max_words:
        problems.append(f"too long ({words} words > {max_words})")
    marks = text.count("?")
    if marks == 0:
        problems.append("not phrased as a question")
    if marks > max_questions:
        problems.append(f"too many sub-questions ({marks} > {max_questions})")
    if found := protected_terms(text):
        problems.append(f"mentions protected attributes: {', '.join(found)}")
    if leak_terms and (found := leaked_terms(text, leak_terms)):
        problems.append(f"gives away the expected answer: {', '.join(found)}")
    return problems
