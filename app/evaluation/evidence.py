import re
import unicodedata
from difflib import SequenceMatcher
from typing import NamedTuple


class EvidenceMatch(NamedTuple):
    verified: bool
    match_type: str
    start_offset: int | None
    end_offset: int | None


class PreparedAnswer(NamedTuple):
    original: str
    normalized: str
    start_offsets: list[int]
    end_offsets: list[int]


def _hangul_composes(previous: str, current: str) -> bool:
    previous_code = ord(previous)
    current_code = ord(current)
    is_l = 0x1100 <= previous_code <= 0x115F
    is_v = 0x1160 <= current_code <= 0x11A7
    is_t = 0x11A8 <= current_code <= 0x11FF
    previous_is_v = 0x1160 <= previous_code <= 0x11A7
    syllable_has_no_final = (
        0xAC00 <= previous_code <= 0xD7A3
        and (previous_code - 0xAC00) % 28 == 0
    )
    return (is_l and is_v) or ((previous_is_v or syllable_has_no_final) and is_t)


def _normalize_text_with_offsets(
    text: str,
) -> tuple[str, list[int], list[int]]:
    chars: list[str] = []
    starts: list[int] = []
    ends: list[int] = []

    index = 0
    while index < len(text):
        cluster_start = index
        index += 1
        while index < len(text) and (
            unicodedata.combining(text[index]) > 0
            or _hangul_composes(text[index - 1], text[index])
        ):
            index += 1

        cluster = unicodedata.normalize("NFKC", text[cluster_start:index])
        cluster = (
            cluster.replace("\u2018", "'")
            .replace("\u2019", "'")
            .replace("\u201c", '"')
            .replace("\u201d", '"')
            .casefold()
        )
        for char in cluster:
            if char.isspace():
                if chars and chars[-1] != " ":
                    chars.append(" ")
                    starts.append(cluster_start)
                    ends.append(index)
                continue
            chars.append(char)
            starts.append(cluster_start)
            ends.append(index)

    if chars and chars[-1] == " ":
        chars.pop()
        starts.pop()
        ends.pop()
    return "".join(chars), starts, ends


def normalize_text(text: str) -> tuple[str, list[int]]:
    normalized, start_offsets, _ = _normalize_text_with_offsets(text)
    return normalized, start_offsets


def prepare_answer(answer: str) -> PreparedAnswer:
    normalized, start_offsets, end_offsets = _normalize_text_with_offsets(answer)
    return PreparedAnswer(answer, normalized, start_offsets, end_offsets)


def verify_prepared_evidence(
    prepared: PreparedAnswer, quote: str
) -> EvidenceMatch:
    if len(quote) < 12 or len(quote.split()) < 3:
        return EvidenceMatch(False, "none", None, None)

    exact_start = prepared.original.find(quote)
    if exact_start >= 0:
        return EvidenceMatch(
            True, "exact", exact_start, exact_start + len(quote)
        )

    normalized_quote, _, _ = _normalize_text_with_offsets(quote)
    normalized_start = prepared.normalized.find(normalized_quote)
    if normalized_start >= 0:
        last_index = normalized_start + len(normalized_quote) - 1
        return EvidenceMatch(
            True,
            "normalized",
            prepared.start_offsets[normalized_start],
            prepared.end_offsets[last_index],
        )

    quote_words = normalized_quote.split()
    answer_matches = list(re.finditer(r"\S+", prepared.normalized))
    window = len(quote_words)
    if window == 0 or len(answer_matches) < window:
        return EvidenceMatch(False, "none", None, None)

    best_ratio = 0.0
    best_start = 0
    best_end = 0
    for start in range(len(answer_matches) - window + 1):
        first = answer_matches[start]
        last = answer_matches[start + window - 1]
        candidate = prepared.normalized[first.start() : last.end()]
        ratio = SequenceMatcher(None, normalized_quote, candidate).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_start = first.start()
            best_end = last.end()
    if best_ratio >= 0.90:
        return EvidenceMatch(
            True,
            "fuzzy",
            prepared.start_offsets[best_start],
            prepared.end_offsets[best_end - 1],
        )
    return EvidenceMatch(False, "none", None, None)


def verify_evidence(answer: str, quote: str) -> EvidenceMatch:
    return verify_prepared_evidence(prepare_answer(answer), quote)
