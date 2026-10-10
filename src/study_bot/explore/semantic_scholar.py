"""Semantic Scholar paper search (free; an optional free API key raises the rate limit)."""

import httpx

from study_bot.explore.http import get_with_retry
from study_bot.models import WebSource

API_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
_FIELDS = "title,abstract,year,authors,citationCount,externalIds,url,openAccessPdf"


def search_semantic_scholar(
    client: httpx.Client, query: str, limit: int = 3, api_key: str = ""
) -> list[WebSource]:
    """Papers for `query`, with citation counts and open-access PDF links when available."""
    headers = {"x-api-key": api_key} if api_key else None
    params = {"query": query, "limit": str(limit), "fields": _FIELDS}
    data = get_with_retry(client, API_URL, params=params, headers=headers, retries=1).json()
    papers = []
    for item in data.get("data") or []:
        ids = item.get("externalIds") or {}
        arxiv_id = ids.get("ArXiv")
        doi = ids.get("DOI")
        url = item.get("url") or (f"https://doi.org/{doi}" if doi else None)
        if not item.get("title") or not url:
            continue
        authors = [a.get("name", "") for a in item.get("authors") or []]
        papers.append(
            WebSource(
                kind="paper",
                title=item["title"],
                url=url,
                text=(item.get("abstract") or "").strip(),
                provider="Semantic Scholar",
                authors=", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
                if authors
                else None,
                year=item.get("year"),
                citation_count=item.get("citationCount"),
                pdf_url=(item.get("openAccessPdf") or {}).get("url") or None,
                doi=doi,
                arxiv_id=arxiv_id,
            )
        )
    return papers
