"""Maps file extensions to loaders."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from study_bot.ingestion.loaders.base import Loader
from study_bot.ingestion.loaders.docx import DocxLoader
from study_bot.ingestion.loaders.media import MediaLoader
from study_bot.ingestion.loaders.pdf import PdfLoader
from study_bot.ingestion.loaders.pptx import PptxLoader
from study_bot.ingestion.loaders.text import TextLoader
from study_bot.ingestion.transcribe import Transcriber

if TYPE_CHECKING:
    from study_bot.ingestion.image_transcriber import ImageTranscriber

_LOADERS: dict[str, type[Loader]] = {
    ".pdf": PdfLoader,
    ".pptx": PptxLoader,
    ".docx": DocxLoader,
    ".md": TextLoader,
    ".markdown": TextLoader,
    ".txt": TextLoader,
}


class UnsupportedFileType(ValueError):
    """Raised when no loader exists for a file extension."""


MEDIA_EXTENSIONS = frozenset(
    {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".mp4", ".mkv", ".mov", ".webm", ".avi"}
)

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"})


def supported_extensions() -> set[str]:
    """Extensions the ingestion pipeline can handle."""
    return set(_LOADERS) | MEDIA_EXTENSIONS | IMAGE_EXTENSIONS


def is_media(path: Path) -> bool:
    """True for audio/video files, which are transcribed locally."""
    return path.suffix.lower() in MEDIA_EXTENSIONS


def is_image(path: Path) -> bool:
    """True for image files, which are OCR'd via Gemini Vision."""
    return path.suffix.lower() in IMAGE_EXTENSIONS


def get_loader(
    path: Path,
    transcriber: Transcriber | None = None,
    file_hash: str = "",
    image_transcriber: ImageTranscriber | None = None,
) -> Loader:
    """Return a loader instance for `path`, or raise `UnsupportedFileType`.

    Audio/video needs a `transcriber` and the file's hash (the transcript cache key).
    Images need an `image_transcriber` and the file hash.
    """
    if is_media(path):
        if transcriber is None:
            raise UnsupportedFileType(f"Transcription is not available for {path.name}")
        return MediaLoader(transcriber, file_hash)
    if is_image(path):
        if image_transcriber is None:
            raise UnsupportedFileType(
                f"Image OCR is not available for {path.name} "
                "(Gemini API key required — check your .env)"
            )
        from study_bot.ingestion.loaders.image import ImageLoader
        return ImageLoader(image_transcriber, file_hash)
    loader_cls = _LOADERS.get(path.suffix.lower())
    if loader_cls is None:
        raise UnsupportedFileType(f"No loader for '{path.suffix}' files: {path.name}")
    return loader_cls()
