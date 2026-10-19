"""Image loader: sends the image to Gemini Vision for OCR transcription."""

from pathlib import Path

from study_bot.ingestion.image_transcriber import ImageTranscriber
from study_bot.models import Location, RawSegment


class ImageLoader:
    """Transcribes a handwritten or printed image to text via OCR."""

    def __init__(self, transcriber: ImageTranscriber, file_hash: str) -> None:
        self._transcriber = transcriber
        self._file_hash = file_hash

    def load(self, path: Path) -> list[RawSegment]:
        """Return the transcribed image as a single segment (location page=1)."""
        text = self._transcriber.transcribe(path, self._file_hash)
        return [RawSegment(text=text, location=Location(page=1))]
