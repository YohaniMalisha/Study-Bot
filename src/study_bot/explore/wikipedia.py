"""Wikipedia search via the MediaWiki API: article intros as plain text (free, no key)."""

import httpx

from study_bot.explore.http import get_with_retry
from study_bot.models import WebSource

API_URL = "https://en.wikipedia.org/w/api.php"
_MAX_CHARS = 1500


def search_wikipedia(client: httpx.Client, query: str, limit: int = 2) -> list[WebSource]:
    """Top Wikipedia articles for `query` with their plain-text intro, best match first."""
    params = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": str(limit),
        "prop": "extracts|info",
        "exintro": "1",
        "explaintext": "1",
        "inprop": "url",
    }
    data = get_with_retry(client, API_URL, params=params).json()
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    results = []
    for page in pages:
        text = (page.get("extract") or "").strip()
        if not text:
            continue
        if len(text) > _MAX_CHARS:
            text = text[:_MAX_CHARS].rsplit(" ", 1)[0] + "…"
        results.append(
            WebSource(
                kind="wikipedia",
                title=page["title"],
                url=page.get("fullurl") or f"https://en.wikipedia.org/?curid={page['pageid']}",
                text=text,
                provider="Wikipedia",
            )
        )
    return results
