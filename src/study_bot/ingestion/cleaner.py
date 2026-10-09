"""Text cleaning: drop repeated headers/footers and normalise whitespace.

Locations are never touched; only the text of each segment changes.
"""

import re
from collections import Counter

from study_bot.models import RawSegment

_EDGE_LINES = 2  # how many lines at the top/bottom of a page count as header/footer candidates
_MIN_PAGES_FOR_HEADER_DETECTION = 3
_REPEAT_FRACTION = 0.5


def _line_key(line: str) -> str:
    """Normalise a line so 'Page 3' and 'Page 4' compare equal."""
    return re.sub(r"\d+", "#", line.strip().lower())


def _edge_keys(text: str) -> set[str]:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    edges = lines[:_EDGE_LINES] + lines[-_EDGE_LINES:]
    return {_line_key(ln) for ln in edges}


def find_repeated_lines(segments: list[RawSegment]) -> set[str]:
    """Return normalised lines that appear at the edge of most pages (headers/footers)."""
    if len(segments) < _MIN_PAGES_FOR_HEADER_DETECTION:
        return set()
    counts = Counter(key for seg in segments for key in _edge_keys(seg.text))
    threshold = _REPEAT_FRACTION * len(segments)
    return {key for key, n in counts.items() if n >= threshold and key}


def normalise_whitespace(text: str) -> str:
    """Join hyphenated line breaks, unwrap single newlines, keep paragraph breaks."""
    text = text.replace("­", "")  # soft hyphens
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}", "\n\n", text)
    paragraphs = [p.replace("\n", " ").strip() for p in text.split("\n\n")]
    return "\n\n".join(p for p in paragraphs if p)


def clean_segments(segments: list[RawSegment]) -> list[RawSegment]:
    """Remove repeated headers/footers, normalise whitespace, drop segments left empty."""
    repeated = find_repeated_lines(segments)
    cleaned: list[RawSegment] = []
    for seg in segments:
        lines = [ln for ln in seg.text.splitlines() if _line_key(ln) not in repeated]
        text = normalise_whitespace("\n".join(lines))
        if text:
            cleaned.append(seg.model_copy(update={"text": text}))
    return cleaned
