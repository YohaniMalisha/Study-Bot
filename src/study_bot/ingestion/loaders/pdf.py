"""PDF loader using PyMuPDF; one segment per page."""

from pathlib import Path

import pymupdf

from study_bot.models import Location, RawSegment


class PdfLoader:
    """Extracts text page by page, keeping 1-based page numbers."""

    def load(self, path: Path) -> list[RawSegment]:
        """Return one segment per non-empty page."""
        segments: list[RawSegment] = []
        with pymupdf.open(path) as doc:
            for page_number, page in enumerate(doc, start=1):
                text = page.get_text("text", sort=True)
                if text.strip():
                    segments.append(RawSegment(text=text, location=Location(page=page_number)))
        return segments
