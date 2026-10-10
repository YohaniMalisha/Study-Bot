"""Maps file extensions to loaders."""

from pathlib import Path

from study_bot.ingestion.loaders.base import Loader
from study_bot.ingestion.loaders.docx import DocxLoader
from study_bot.ingestion.loaders.pdf import PdfLoader
from study_bot.ingestion.loaders.pptx import PptxLoader
from study_bot.ingestion.loaders.text import TextLoader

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


def supported_extensions() -> set[str]:
    """Extensions the ingestion pipeline can handle."""
    return set(_LOADERS)


def get_loader(path: Path) -> Loader:
    """Return a loader instance for `path`, or raise `UnsupportedFileType`."""
    loader_cls = _LOADERS.get(path.suffix.lower())
    if loader_cls is None:
        raise UnsupportedFileType(f"No loader for '{path.suffix}' files: {path.name}")
    return loader_cls()
