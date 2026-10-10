"""arXiv API search (free, no key). arXiv asks for at most one request every 3 seconds."""

import re
import threading
import time
import xml.etree.ElementTree as ET

import httpx

from study_bot.explore.http import get_with_retry
from study_bot.explore.query import search_terms
from study_bot.models import WebSource

API_URL = "https://export.arxiv.org/api/query"
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
_MIN_INTERVAL = 3.0
_ID = re.compile(r"arxiv\.org/abs/([^v\s]+)")
_lock = threading.Lock()
_last_call = 0.0


def build_query(question: str) -> str:
    """'What is exploratory data analysis?' -> 'all:exploratory AND all:data AND all:analysis'."""
    return " AND ".join(f"all:{t}" for t in search_terms(question, max_terms=5))


def _throttle() -> None:
    global _last_call
    with _lock:
        wait = _MIN_INTERVAL - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def parse_feed(xml_text: str) -> list[WebSource]:
    """Parse an arXiv Atom feed into paper results."""
    root = ET.fromstring(xml_text)
    papers = []
    for entry in root.findall("a:entry", _NS):
        abs_url = (entry.findtext("a:id", "", _NS) or "").strip()
        match = _ID.search(abs_url)
        if not match:
            continue
        authors = [a.findtext("a:name", "", _NS) for a in entry.findall("a:author", _NS)]
        pdf = next(
            (lk.get("href") for lk in entry.findall("a:link", _NS) if lk.get("title") == "pdf"),
            None,
        )
        published = entry.findtext("a:published", "", _NS) or ""
        papers.append(
            WebSource(
                kind="paper",
                title=" ".join((entry.findtext("a:title", "", _NS) or "").split()),
                url=abs_url.replace("http://", "https://"),
                text=" ".join((entry.findtext("a:summary", "", _NS) or "").split()),
                provider="arXiv",
                authors=_format_authors(authors),
                year=int(published[:4]) if published[:4].isdigit() else None,
                pdf_url=pdf,
                doi=entry.findtext("arxiv:doi", None, _NS),
                arxiv_id=match.group(1),
            )
        )
    return papers


def search_arxiv(client: httpx.Client, question: str, limit: int = 3) -> list[WebSource]:
    """Most relevant arXiv papers for the question's content words."""
    query = build_query(question)
    if not query:
        return []
    _throttle()
    params = {"search_query": query, "max_results": str(limit), "sortBy": "relevance"}
    return parse_feed(get_with_retry(client, API_URL, params=params).text)


def _format_authors(names: list[str]) -> str | None:
    names = [n.strip() for n in names if n and n.strip()]
    if not names:
        return None
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
