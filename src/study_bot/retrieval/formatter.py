"""Turns retrieved chunks into numbered, labelled context blocks and source references."""

from study_bot.models import RetrievedChunk, SourceRef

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
