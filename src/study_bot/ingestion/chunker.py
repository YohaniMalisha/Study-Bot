"""Sentence-aware chunking with token overlap.

Chunks never cross a segment (page / slide / transcript segment) boundary, so each chunk has
one exact location to cite. Within a segment, whole sentences are packed up to `chunk_size`
tokens, and the trailing sentences of each chunk (up to `overlap` tokens) are repeated at the
start of the next one so context is not lost at the seams.
"""

import re
from collections.abc import Callable

from study_bot.models import Chunk, DocumentMeta, RawSegment

TokenCounter = Callable[[str], int]

# Split after . ! ? (optionally followed by a closing quote/bracket) when the next sentence
# starts with an uppercase letter, digit, quote or bracket; also split on paragraph breaks.
_SENTENCE_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"')\]]))\s+(?=[A-Z0-9\"'(\[])|\n{2,}")


def split_sentences(text: str) -> list[str]:
    """Split text into sentences (paragraph breaks also end a sentence)."""
    return [s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()]


def _split_long(sentence: str, chunk_size: int, count: TokenCounter) -> list[str]:
    """Hard-split a single sentence longer than `chunk_size` on word boundaries."""
    pieces: list[str] = []
    current: list[str] = []
    for word in sentence.split():
        candidate = " ".join([*current, word])
        if current and count(candidate) > chunk_size:
            pieces.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        pieces.append(" ".join(current))
    return pieces


def chunk_text(text: str, chunk_size: int, overlap: int, count: TokenCounter) -> list[str]:
    """Pack sentences into chunks of at most `chunk_size` tokens with ~`overlap` token overlap."""
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    units: list[tuple[str, int]] = []
    for sentence in split_sentences(text):
        n = count(sentence)
        if n > chunk_size:
            units.extend((p, count(p)) for p in _split_long(sentence, chunk_size, count))
        else:
            units.append((sentence, n))

    chunks: list[str] = []
    current: list[tuple[str, int]] = []
    current_tokens = 0
    for unit in units:
        if current and current_tokens + unit[1] > chunk_size:
            chunks.append(" ".join(s for s, _ in current))
            current = _overlap_tail(current, overlap, chunk_size - unit[1])
            current_tokens = sum(n for _, n in current)
        current.append(unit)
        current_tokens += unit[1]
    if current:
        chunks.append(" ".join(s for s, _ in current))
    return chunks


def _overlap_tail(units: list[tuple[str, int]], overlap: int, room: int) -> list[tuple[str, int]]:
    """Trailing whole sentences totalling <= `overlap` tokens that still leave room for the next."""
    budget = min(overlap, room)
    tail: list[tuple[str, int]] = []
    total = 0
    for unit in reversed(units):
        if total + unit[1] > budget:
            break
        tail.insert(0, unit)
        total += unit[1]
    return tail


def chunk_segments(
    segments: list[RawSegment],
    doc: DocumentMeta,
    chunk_size: int,
    overlap: int,
    count: TokenCounter,
) -> list[Chunk]:
    """Chunk each segment separately and attach document metadata and location."""
    chunks: list[Chunk] = []
    for seg in segments:
        for text in chunk_text(seg.text, chunk_size, overlap, count):
            index = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}-{index}",
                    text=text,
                    chunk_index=index,
                    location=seg.location,
                    doc=doc,
                )
            )
    return chunks
