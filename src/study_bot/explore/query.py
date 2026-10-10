"""Turns a natural-language question into search terms for keyword-based APIs."""

import re

_STOPWORDS = frozenset(
    [
        "a",
        "about",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "do",
        "does",
        "did",
        "explain",
        "for",
        "from",
        "give",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "please",
        "should",
        "so",
        "tell",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "this",
        "those",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "define",
        "definition",
        "meaning",
        "mean",
        "means",
        "difference",
        "between",
        "vs",
        "versus",
    ]
)
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+\-]*")


def search_terms(question: str, max_terms: int = 8) -> list[str]:
    """Content words from the question, in order, without stopwords or duplicates."""
    terms: list[str] = []
    for word in _WORD.findall(question):
        lower = word.lower()
        if lower not in _STOPWORDS and len(lower) > 1 and lower not in terms:
            terms.append(lower)
    return terms[:max_terms]


def keyword_query(question: str) -> str:
    """Space-separated content words, e.g. 'What is EDA?' -> 'eda'."""
    return " ".join(search_terms(question))
