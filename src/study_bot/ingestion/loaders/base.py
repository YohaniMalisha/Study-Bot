"""Loader interface: every file format turns into a list of located text segments."""

from pathlib import Path
from typing import Protocol

from study_bot.models import RawSegment


class Loader(Protocol):
    """Extracts text from one file type, keeping page / slide / timestamp locations."""

    def load(self, path: Path) -> list[RawSegment]:
        """Return one segment per natural unit of the file (page, slide, transcript segment)."""
        ...
