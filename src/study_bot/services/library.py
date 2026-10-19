"""The student's library: upload files into modules, list, re-ingest and delete documents."""

import logging
import re
from pathlib import Path

import httpx
from pydantic import BaseModel

from study_bot.config import Settings
from study_bot.ingestion.pipeline import IngestionPipeline, slugify
from study_bot.ingestion.router import is_media, supported_extensions
from study_bot.ingestion.transcribe import Transcript
from study_bot.models import IngestResult, WebSource
from study_bot.store.registry import DocumentRecord, Registry

logger = logging.getLogger(__name__)

_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class ModuleInfo(BaseModel):
    """A module as shown on the Files page."""

    slug: str
    folder: str  # folder name under data/raw/
    documents: list[DocumentRecord]


def safe_filename(name: str) -> str:
    """Keep only the file name and drop characters Windows doesn't allow."""
    name = Path(name.replace("\\", "/")).name
    cleaned = _UNSAFE_CHARS.sub("_", name).strip(" .")
    if not cleaned:
        raise ValueError(f"Invalid file name: {name!r}")
    return cleaned


def safe_folder(name: str) -> str:
    """Folder name for a new module: the name as typed, minus unsafe characters."""
    cleaned = " ".join(_UNSAFE_CHARS.sub(" ", name).split()).strip(" .")
    if not slugify(cleaned):
        raise ValueError("Module name must contain letters or numbers")
    return cleaned


class LibraryService:
    """Manages files under data/raw/ and keeps the index in sync."""

    def __init__(self, settings: Settings, pipeline: IngestionPipeline, registry: Registry) -> None:
        self.settings = settings
        self.pipeline = pipeline
        self.registry = registry

    @staticmethod
    def extensions() -> list[str]:
        """Supported extensions without the dot, e.g. ['pdf', 'pptx']."""
        return sorted(ext.lstrip(".") for ext in supported_extensions())

    def modules(self) -> list[ModuleInfo]:
        """Modules with their documents, including empty module folders."""
        by_slug: dict[str, ModuleInfo] = {}
        for doc in self.registry.list_documents():
            folder = self._folder_of(doc)
            info = by_slug.setdefault(
                doc.module, ModuleInfo(slug=doc.module, folder=folder, documents=[])
            )
            info.documents.append(doc)
        raw = self.settings.raw_dir
        if raw.is_dir():
            for folder in sorted(p for p in raw.iterdir() if p.is_dir()):
                by_slug.setdefault(
                    slugify(folder.name),
                    ModuleInfo(slug=slugify(folder.name), folder=folder.name, documents=[]),
                )
        return sorted(by_slug.values(), key=lambda m: m.slug)

    def add_file(self, module_folder: str, filename: str, data: bytes) -> IngestResult:
        """Save an uploaded file into data/raw/<module>/ and ingest it (replaces same name)."""
        folder = safe_folder(module_folder)
        name = safe_filename(filename)
        if Path(name).suffix.lower() not in supported_extensions():
            raise ValueError(f"Unsupported file type: {name}")
        target = self.settings.raw_dir / folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        logger.info("Saved upload to %s", target)
        return self.pipeline.ingest_file(target)

    def add_paper(self, module_folder: str, paper: WebSource) -> IngestResult:
        """Download a paper's open-access PDF and ingest it into the library.

        Raises ValueError when no PDF URL is available (save to reading list instead).
        """
        if not paper.pdf_url:
            raise ValueError(
                f"No open-access PDF for '{paper.title}'. "
                "You can save it to your reading list once that feature is ready."
            )
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            resp = client.get(paper.pdf_url)
            resp.raise_for_status()
        content_type = resp.headers.get("content-type", "")
        if "pdf" not in content_type and not paper.pdf_url.endswith(".pdf"):
            raise ValueError(
                f"The URL for '{paper.title}' did not return a PDF "
                f"(content-type: {content_type}). Try opening the link manually."
            )
        safe_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", paper.title[:80]).strip(" .")
        filename = safe_title + ".pdf"
        return self.add_file(module_folder, filename, resp.content)

    def reingest(self, doc_id: str) -> IngestResult:
        """Re-process a document from its file, even if unchanged."""
        doc = self._get(doc_id)
        path = self.settings.data_dir / doc.source_file
        if not path.is_file():
            raise FileNotFoundError(f"File no longer exists: {doc.source_file}")
        return self.pipeline.ingest_file(path, module=doc.module, force=True)

    def delete(self, doc_id: str, delete_file: bool = True) -> None:
        """Remove a document from the index and, by default, its file from data/raw/."""
        doc = self._get(doc_id)
        self.pipeline.delete(doc_id)
        path = self.settings.data_dir / doc.source_file
        raw = self.settings.raw_dir.resolve()
        if delete_file and path.is_file() and path.resolve().is_relative_to(raw):
            path.unlink()
            logger.info("Deleted file %s", path)

    def transcript(self, doc_id: str) -> Transcript | None:
        """The cached transcript of a recording, or None for other documents."""
        doc = self._get(doc_id)
        cache_file = self.settings.transcripts_dir / f"{doc.file_hash}.json"
        if not is_media(Path(doc.source_file)) or not cache_file.is_file():
            return None
        return Transcript.model_validate_json(cache_file.read_text(encoding="utf-8"))

    def _get(self, doc_id: str) -> DocumentRecord:
        doc = self.registry.get_document(doc_id)
        if doc is None:
            raise KeyError(f"No document with id {doc_id}")
        return doc

    @staticmethod
    def _folder_of(doc: DocumentRecord) -> str:
        """'raw/Big Data and Mining/Slides/x.pdf' -> 'Big Data and Mining'."""
        parts = doc.source_file.split("/")
        return parts[1] if len(parts) > 2 and parts[0] == "raw" else doc.module
