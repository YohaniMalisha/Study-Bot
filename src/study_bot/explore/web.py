"""Runs the free web searches in parallel: Wikipedia for explanations, arXiv + S2 for papers."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx

from study_bot.explore.arxiv_client import search_arxiv
from study_bot.explore.http import make_client
from study_bot.explore.papers import dedupe_papers
from study_bot.explore.query import keyword_query
from study_bot.explore.semantic_scholar import search_semantic_scholar
from study_bot.explore.wikipedia import search_wikipedia
from study_bot.models import WebSource

logger = logging.getLogger(__name__)

SearchFn = Callable[[httpx.Client, str], list[WebSource]]


class WebSearcher:
    """Searches every source; a source that fails or is rate-limited is skipped, not fatal."""

    def __init__(
        self,
        client: httpx.Client,
        wiki_limit: int = 2,
        paper_limit: int = 3,
        semantic_scholar_key: str = "",
        sources: dict[str, SearchFn] | None = None,
    ) -> None:
        self.client = client
        self.wiki_limit = wiki_limit
        self.paper_limit = paper_limit
        self.sources = sources or {
            "wikipedia": lambda c, q: search_wikipedia(c, keyword_query(q) or q, wiki_limit),
            "arxiv": lambda c, q: search_arxiv(c, q, paper_limit),
            "semantic_scholar": lambda c, q: search_semantic_scholar(
                c, keyword_query(q) or q, paper_limit, semantic_scholar_key
            ),
        }

        self.notices: list[str] = []  # setup hints to show the user

    @classmethod
    def from_settings(
        cls, contact_email: str, semantic_scholar_key: str, paper_limit: int = 3
    ) -> "WebSearcher":
        """Build with a real HTTP client; Wikipedia is skipped without a contact email."""
        searcher = cls(
            make_client(contact_email),
            paper_limit=paper_limit,
            semantic_scholar_key=semantic_scholar_key,
        )
        if not contact_email:
            del searcher.sources["wikipedia"]
            searcher.notices.append(
                "Wikipedia is off: it requires a contact email. Set CONTACT_EMAIL in .env."
            )
        if not semantic_scholar_key:
            searcher.notices.append(
                "Semantic Scholar is often busy without a free API key "
                "(SEMANTIC_SCHOLAR_API_KEY in .env)."
            )
        return searcher

    def search(self, question: str) -> list[WebSource]:
        """Wikipedia articles first, then de-duplicated papers (at most `paper_limit`)."""
        with ThreadPoolExecutor(max_workers=len(self.sources)) as pool:
            futures = {
                name: pool.submit(fn, self.client, question) for name, fn in self.sources.items()
            }
            results: dict[str, list[WebSource]] = {}
            for name, future in futures.items():
                try:
                    results[name] = future.result()
                except Exception as exc:  # any failure in one source must not break the answer
                    logger.warning("Web source %s failed: %s", name, exc)
                    results[name] = []
        wiki = results.get("wikipedia", [])
        papers = dedupe_papers(results.get("semantic_scholar", []), results.get("arxiv", []))
        papers = [p for p in papers if p.text][: self.paper_limit]  # need an abstract to use it
        return [*wiki, *papers]
