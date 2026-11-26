"""Compare speech-to-text vendors on one recorded answer.

Metrics are deliberately simple and explainable:

* WER (word error rate) against a reference the tester types: (substitutions +
  deletions + insertions) / words in the reference. 0 = perfect, 0.25 = one word
  in four wrong. Only shown when a reference is given.
* Agreement: how close each transcript is to the other vendors' transcripts
  (1 - average pairwise WER). Without a reference this is the best available
  hint: a vendor that disagrees with everyone else is usually the one that misheard.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def words(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())


def wer(reference: str, hypothesis: str) -> float | None:
    ref, hyp = words(reference), words(hypothesis)
    if not ref:
        return None
    # Classic Levenshtein distance over words, one row at a time.
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, start=1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return round(prev[-1] / len(ref), 4)


def agreement(texts: list[str]) -> list[float | None]:
    """For each transcript: 1 - mean WER against every other transcript (symmetrised)."""
    out: list[float | None] = []
    for i, a in enumerate(texts):
        scores = []
        for j, b in enumerate(texts):
            if i == j or not words(a) or not words(b):
                continue
            pair = [x for x in (wer(a, b), wer(b, a)) if x is not None]
            if pair:
                scores.append(sum(pair) / len(pair))
        out.append(round(max(0.0, 1 - sum(scores) / len(scores)), 4) if scores else None)
    return out
