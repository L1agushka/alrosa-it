# Adapted from Sinoniks b879241, retrieval/ranking.py and retrieval/lexical.py.
"""Request-local BM25 over already authorized units; no corpus or token cache."""

import math
import re
from collections import Counter
from typing import Any

from snowballstemmer import stemmer  # type: ignore[import-untyped]

TOKEN = re.compile(r"[\w]+(?:[.,/-][\w]+)*", re.UNICODE)
# Function words alone cannot support a search result for a new question.
STOP_WORDS = frozenset(
    {
        "а",
        "был",
        "была",
        "быть",
        "в",
        "во",
        "где",
        "да",
        "для",
        "до",
        "за",
        "и",
        "из",
        "или",
        "как",
        "какая",
        "какие",
        "какой",
        "когда",
        "кто",
        "ли",
        "мне",
        "на",
        "о",
        "об",
        "от",
        "по",
        "под",
        "при",
        "про",
        "с",
        "со",
        "у",
        "что",
        "это",
        "a",
        "an",
        "and",
        "at",
        "for",
        "from",
        "in",
        "is",
        "of",
        "on",
        "or",
        "the",
        "to",
        "what",
        "when",
        "where",
        "with",
    }
)
GENERIC_IDENTIFIER_WORDS = frozenset({"код", "code", "идентификатор", "identifier"})


def query_terms(query: str) -> tuple[set[str], set[str]]:
    """Preserve exact numeric/code tokens without assuming a partner vocabulary."""
    terms = set(TOKEN.findall(query.casefold())) - STOP_WORDS
    return terms, {term for term in terms if any(char.isdigit() for char in term)}

PROFILE = "hybrid_minilm_bm25_ru_v2"
RUSSIAN = re.compile(r"[а-яё]{4,}")


# Offline domain vocabulary complements lexical matches without exporting documents.
CONCEPTS = {
    "озу": ("озу", "ram", "оперативная память", "оперативной памяти", "оперативную память"),
    "процессор": ("процессор", "cpu", "ядра", "ядер"),
    "печать": ("принтер", "распечатать", "печать", "распечатка"),
    "хранилище": ("ssd", "hdd", "накопитель", "диск"),
    "офисныйпакет": ("офисный пакет", "офисное по", "офисные приложения"),
}


CONCEPT_PATTERNS = {
    key: re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, terms)) + r")(?!\w)")
    for key, terms in CONCEPTS.items()
}


def enriched(text: str) -> str:
    folded = text.casefold()
    return text + " " + " ".join(key for key, pattern in CONCEPT_PATTERNS.items() if pattern.search(folded))


def lexical_scores(query: str, texts: list[str]) -> list[float]:
    """Score without using inaccessible documents in document-frequency statistics."""
    terms, identifiers = query_terms(enriched(query))
    if not terms or not texts:
        return [0.0] * len(texts)
    # Snowball objects are mutable and not thread-safe. One instance per invocation.
    russian: Any = stemmer("russian")
    local_tokens: dict[str, str] = {}

    def normalize(term: str) -> str:
        if not RUSSIAN.fullmatch(term):
            return term
        if term in local_tokens:
            return local_tokens[term]
        normalized_term = str(russian.stemWord(term))
        if len(local_tokens) < 50_000:
            local_tokens[term] = normalized_term
        return normalized_term

    normalized = {normalize(term) for term in terms}
    # Some Russian forms produce stems that differ by one final letter (печать / печати).
    # Keep exact identifiers intact and only use an unambiguous Russian prefix.
    longer_by_prefix: dict[str, set[str]] = {}
    for term in normalized:
        if len(term) >= 5 and RUSSIAN.fullmatch(term):
            longer_by_prefix.setdefault(term[:-1], set()).add(term)
    generic = {normalize(term) for term in GENERIC_IDENTIFIER_WORDS}
    counts: list[Counter[str]] = []
    lengths: list[int] = []
    allowed: list[bool] = []
    frequencies: Counter[str] = Counter()
    for text in texts:
        tokens = TOKEN.findall(enriched(text).casefold())
        # Exact numeric/code matching happens BEFORE stemming, including mixed scripts.
        valid = not identifiers or bool(identifiers.intersection(tokens))
        counts_for_query: Counter[str] = Counter()
        for token in tokens:
            token = normalize(token)
            if token in normalized:
                counts_for_query[token] += 1
            elif RUSSIAN.fullmatch(token):
                longer = longer_by_prefix.get(token, set())
                if len(longer) == 1:
                    counts_for_query[next(iter(longer))] += 1
                elif len(token) >= 5 and token[:-1] in normalized:
                    counts_for_query[token[:-1]] += 1
        matches = set(counts_for_query)
        if normalized - generic and matches <= generic:
            valid = False
        allowed.append(valid)
        counts.append(counts_for_query)
        lengths.append(len(tokens))
        frequencies.update(matches)
    average = sum(lengths) / len(lengths) or 1.0
    idfs = {
        term: math.log1p((len(texts) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
        for term in normalized
    }
    result = []
    for permitted, count, length in zip(allowed, counts, lengths, strict=True):
        score = 0.0
        if permitted:
            for term, frequency in sorted(count.items()):
                score += (
                    idfs[term]
                    * frequency
                    * 2.2
                    / (frequency + 1.2 * (0.25 + 0.75 * length / average))
                )
        # A bounded relevance score, never a probability/confidence in the answer.
        result.append(score / (1 + score))
    return result


def rank_scores(query: str, texts: list[str]) -> list[float]:
    from .semantic import similarities, logger

    lexical = lexical_scores(query, texts)
    terms, identifiers = query_terms(query)
    # Mixed references such as OFF-003 must never match another workstation.
    # Ordinary quantities such as "16 ГБ" can still use semantic retrieval.
    if not terms or terms == identifiers or any(
        any(c.isalpha() for c in term) and "-" in term for term in identifiers
    ):
        return lexical
    try:
        cosine = similarities(query, texts)
    except Exception as exc:
        logger.warning("Semantic retrieval unavailable (%s), using BM25", type(exc).__name__)
        return lexical
    return [0.45 * exact + 0.55 * max(0.0, semantic) if exact or semantic >= 0.52 else 0.0
            for exact, semantic in zip(lexical, cosine, strict=True)]
