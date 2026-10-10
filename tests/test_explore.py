"""Web search clients with mocked HTTP (no real network calls)."""

import httpx
import pytest

from study_bot.explore import arxiv_client
from study_bot.explore.http import WebSearchError, get_with_retry
from study_bot.explore.papers import dedupe_papers, normalise_title
from study_bot.explore.query import keyword_query, search_terms
from study_bot.explore.semantic_scholar import search_semantic_scholar
from study_bot.explore.web import WebSearcher
from study_bot.explore.wikipedia import search_wikipedia
from study_bot.models import WebSource

WIKI_JSON = {
    "query": {
        "pages": [
            {
                "pageid": 2,
                "title": "Data analysis",
                "index": 2,
                "extract": "Second.",
                "fullurl": "https://en.wikipedia.org/wiki/Data_analysis",
            },
            {
                "pageid": 1,
                "title": "Exploratory data analysis",
                "index": 1,
                "extract": "In statistics, EDA is an approach.",
                "fullurl": "https://en.wikipedia.org/wiki/Exploratory_data_analysis",
            },
            {"pageid": 3, "title": "Empty", "index": 3, "extract": ""},
        ]
    }
}

ARXIV_XML = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/1706.03762v7</id>
    <published>2017-06-12T17:57:34Z</published>
    <title>Attention Is All
      You Need</title>
    <summary>  The dominant sequence transduction models...  </summary>
    <author><name>Ashish Vaswani</name></author><author><name>Noam Shazeer</name></author>
    <author><name>Niki Parmar</name></author><author><name>Jakob Uszkoreit</name></author>
    <link href="https://arxiv.org/abs/1706.03762v7" rel="alternate" type="text/html"/>
    <link title="pdf" href="https://arxiv.org/pdf/1706.03762v7" rel="related"/>
  </entry>
</feed>"""

S2_JSON = {
    "data": [
        {
            "title": "Attention is All you Need",
            "abstract": None,
            "year": 2017,
            "citationCount": 150000,
            "url": "https://www.semanticscholar.org/paper/abc",
            "externalIds": {"ArXiv": "1706.03762", "DOI": "10.5555/x"},
            "authors": [{"name": "A. Vaswani"}],
            "openAccessPdf": None,
        },
        {
            "title": "BERT",
            "abstract": "Pre-training.",
            "year": 2019,
            "citationCount": 90000,
            "url": "https://www.semanticscholar.org/paper/def",
            "externalIds": {},
            "authors": [],
            "openAccessPdf": {"url": "https://x/bert.pdf"},
        },
    ]
}


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _no_arxiv_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(arxiv_client, "_throttle", lambda: None)


def test_search_terms_drop_stopwords() -> None:
    assert search_terms("What is the difference between EDA and data cleaning?") == [
        "eda",
        "data",
        "cleaning",
    ]
    assert keyword_query("How does self-attention work?") == "self-attention work"


def test_wikipedia_orders_by_rank_and_skips_empty() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        return httpx.Response(200, json=WIKI_JSON)

    results = search_wikipedia(_client(handler), "exploratory data analysis")
    assert [r.title for r in results] == ["Exploratory data analysis", "Data analysis"]
    assert results[0].kind == "wikipedia" and results[0].url.endswith("Exploratory_data_analysis")
    assert seen["gsrsearch"] == "exploratory data analysis" and seen["explaintext"] == "1"


def test_arxiv_parses_feed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["search_query"] == "all:attention AND all:mechanisms"
        return httpx.Response(200, text=ARXIV_XML)

    [paper] = arxiv_client.search_arxiv(_client(handler), "What are attention mechanisms?")
    assert paper.title == "Attention Is All You Need"
    assert paper.arxiv_id == "1706.03762" and paper.year == 2017
    assert paper.authors == "Ashish Vaswani, Noam Shazeer, Niki Parmar et al."
    assert paper.pdf_url == "https://arxiv.org/pdf/1706.03762v7"
    assert paper.url.startswith("https://") and paper.text.startswith("The dominant")


def test_semantic_scholar_parses_and_sends_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "k"
        return httpx.Response(200, json=S2_JSON)

    papers = search_semantic_scholar(_client(handler), "attention", api_key="k")
    assert papers[0].citation_count == 150000 and papers[0].arxiv_id == "1706.03762"
    assert papers[0].text == "" and papers[1].pdf_url == "https://x/bert.pdf"


def test_dedupe_merges_same_paper_across_sources() -> None:
    s2 = [
        WebSource(
            kind="paper",
            title="Attention is All you Need",
            url="s2",
            text="",
            provider="Semantic Scholar",
            citation_count=5,
            arxiv_id="1706.03762",
        )
    ]
    arxiv = [
        WebSource(
            kind="paper",
            title="Attention Is All You Need",
            url="ax",
            text="Abstract",
            provider="arXiv",
            arxiv_id="1706.03762",
            pdf_url="pdf",
        )
    ]
    [merged] = dedupe_papers(s2, arxiv)
    assert merged.provider == "Semantic Scholar" and merged.citation_count == 5
    assert merged.text == "Abstract" and merged.pdf_url == "pdf"  # gaps filled from arXiv
    assert normalise_title("Attention: Is All-You Need!") == "attention is all you need"


def test_get_with_retry_backs_off_then_raises() -> None:
    calls, sleeps = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429)

    with pytest.raises(WebSearchError, match="429"):
        get_with_retry(_client(handler), "https://x", retries=2, sleep=sleeps.append)
    assert len(calls) == 3 and len(sleeps) == 2


def test_get_with_retry_does_not_retry_404() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(404)

    with pytest.raises(WebSearchError):
        get_with_retry(_client(handler), "https://x", sleep=lambda s: None)
    assert len(calls) == 1


def test_web_searcher_combines_and_survives_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if "wikipedia" in host:
            return httpx.Response(200, json=WIKI_JSON)
        if "arxiv" in host:
            return httpx.Response(200, text=ARXIV_XML)
        return httpx.Response(429)  # Semantic Scholar busy

    searcher = WebSearcher(_client(handler))
    searcher.sources["semantic_scholar"] = lambda c, q: (_ for _ in ()).throw(WebSearchError("429"))
    results = searcher.search("What are attention mechanisms?")
    assert [r.kind for r in results] == ["wikipedia", "wikipedia", "paper"]
    assert results[2].provider == "arXiv"


def test_papers_without_abstract_are_dropped() -> None:
    no_abstract = WebSource(kind="paper", title="T", url="u", text="", provider="Semantic Scholar")
    searcher = WebSearcher(httpx.Client(), sources={"semantic_scholar": lambda c, q: [no_abstract]})
    assert searcher.search("q") == []


def test_user_agent_includes_contact_and_library() -> None:
    from study_bot.explore.http import user_agent

    ua = user_agent("me@example.com")
    assert ua.startswith("StudyBot/0.1 (personal study assistant; me@example.com) httpx/")


def test_from_settings_skips_wikipedia_without_contact() -> None:
    searcher = WebSearcher.from_settings("", "")
    assert "wikipedia" not in searcher.sources
    assert any("CONTACT_EMAIL" in n for n in searcher.notices)
    assert "wikipedia" in WebSearcher.from_settings("me@example.com", "k").sources
    assert WebSearcher.from_settings("me@example.com", "k").notices == []
