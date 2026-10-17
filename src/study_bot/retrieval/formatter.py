"""Turns retrieved chunks into numbered, labelled context blocks and source references."""

from study_bot.models import Chunk, RetrievedChunk, SourceRef, WebSource, WebSourceRef

_SNIPPET_CHARS = 400


def source_label(r: RetrievedChunk) -> str:
    """e.g. 'raw/dl/week_03/lecture.pdf, p. 4 (dl, week 3)'."""
    chunk = r.chunk
    parts = [chunk.doc.source_file]
    location = chunk.location.label()
    if location:
        parts.append(location)
    scope = chunk.doc.module + (f", week {chunk.doc.week}" if chunk.doc.week is not None else "")
    return f"{', '.join(parts)} ({scope})"


def format_context(results: list[RetrievedChunk]) -> str:
    """Numbered sources wrapped in <sources> tags, numbered from 1 in retrieval order."""
    blocks = [f"[{n}] {source_label(r)}\n{r.chunk.text}" for n, r in enumerate(results, start=1)]
    return "<sources>\n" + "\n\n".join(blocks) + "\n</sources>"


def to_source_refs(results: list[RetrievedChunk], cited: set[int]) -> list[SourceRef]:
    """Source references for the UI, numbered like the context."""
    refs = []
    for n, r in enumerate(results, start=1):
        text = r.chunk.text
        refs.append(
            SourceRef(
                number=n,
                source_file=r.chunk.doc.source_file,
                location_label=r.chunk.location.label(),
                module=r.chunk.doc.module,
                week=r.chunk.doc.week,
                snippet=text if len(text) <= _SNIPPET_CHARS else text[:_SNIPPET_CHARS] + "…",
                score=round(r.score, 3),
                cited=n in cited,
            )
        )
    return refs


def web_source_label(source: WebSource) -> str:
    """e.g. 'Exploratory data analysis (Wikipedia)' or 'Title (arXiv; Smith et al.; 2021)'."""
    meta = [source.provider]
    if source.authors:
        meta.append(source.authors)
    if source.year:
        meta.append(str(source.year))
    return f"{source.title} ({'; '.join(meta)})"


def format_web_context(sources: list[WebSource]) -> str:
    """Web results numbered W1, W2, … wrapped in <web_sources> tags."""
    blocks = [f"[W{n}] {web_source_label(s)}\n{s.text}" for n, s in enumerate(sources, start=1)]
    return "<web_sources>\n" + "\n\n".join(blocks) + "\n</web_sources>"


def to_web_refs(sources: list[WebSource], cited: set[int]) -> list[WebSourceRef]:
    """Web source references for the UI, numbered like the context."""
    return [
        WebSourceRef(number=n, source=s, cited=n in cited) for n, s in enumerate(sources, start=1)
    ]


def format_chunks_context(chunks: list[Chunk]) -> str:
    """Numbered <sources> block for a list of raw chunks (no retrieval scores)."""

    def _label(c: Chunk) -> str:
        parts = [c.doc.source_file]
        loc = c.location.label()
        if loc:
            parts.append(loc)
        scope = c.doc.module + (f", week {c.doc.week}" if c.doc.week is not None else "")
        return f"{', '.join(parts)} ({scope})"

    blocks = [f"[{n}] {_label(c)}\n{c.text}" for n, c in enumerate(chunks, start=1)]
    return "<sources>\n" + "\n\n".join(blocks) + "\n</sources>"
