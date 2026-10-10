"""Plain text and Markdown loader; the whole file is one segment (no page numbers)."""

from pathlib import Path

from study_bot.models import RawSegment


class TextLoader:
    """Reads .txt / .md files as UTF-8 (falling back to Windows-1252 for old notes)."""

    def load(self, path: Path) -> list[RawSegment]:
        """Return a single segment with the file's text, or none if it's empty."""
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="cp1252", errors="replace")
        return [RawSegment(text=text)] if text.strip() else []
