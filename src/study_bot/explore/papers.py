"""Merge and de-duplicate paper results across arXiv and Semantic Scholar."""

import re

from study_bot.models import WebSource

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalise_title(title: str) -> str:
    """Lowercase alphanumerics only, for matching the same paper across sources."""
    return _NON_ALNUM.sub(" ", title.lower()).strip()


def _keys(paper: WebSource) -> list[str]:
    keys = [f"title:{normalise_title(paper.title)}"]
    if paper.doi:
        keys.append(f"doi:{paper.doi.lower()}")
    if paper.arxiv_id:
        keys.append(f"arxiv:{paper.arxiv_id.lower()}")
    return keys


def _merge(a: WebSource, b: WebSource) -> WebSource:
    """Keep `a`, filling its gaps from `b` (citation counts, PDF link, abstract, IDs)."""
    updates = {
        field: getattr(b, field)
        for field in ("text", "authors", "year", "citation_count", "pdf_url", "doi", "arxiv_id")
        if not getattr(a, field) and getattr(b, field)
    }
    return a.model_copy(update=updates)


def dedupe_papers(*result_lists: list[WebSource]) -> list[WebSource]:
    """Interleave result lists (best of each first) and merge duplicates by DOI/arXiv ID/title."""
    merged: list[WebSource] = []
    index: dict[str, int] = {}
    longest = max((len(r) for r in result_lists), default=0)
    for rank in range(longest):
        for results in result_lists:
            if rank >= len(results):
                continue
            paper = results[rank]
            hit = next((index[k] for k in _keys(paper) if k in index), None)
            if hit is None:
                hit = len(merged)
                merged.append(paper)
            else:
                merged[hit] = _merge(merged[hit], paper)
            for key in _keys(merged[hit]):
                index[key] = hit
    return merged
