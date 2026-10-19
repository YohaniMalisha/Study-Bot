"""Ingestion orchestration: detect → load → clean → chunk → embed → store → register.

Never calls the LLM API. Re-ingesting an unchanged file (same SHA-256) is skipped; a changed
file has its old chunks deleted before the new ones are added.
"""

import hashlib
import logging
import re
from pathlib import Path

from study_bot.config import Settings
from study_bot.ingestion.chunker import chunk_segments
from study_bot.ingestion.cleaner import clean_segments
from study_bot.ingestion.image_transcriber import ImageTranscriber
from study_bot.ingestion.router import get_loader, is_image, is_media, supported_extensions
from study_bot.ingestion.transcribe import Transcriber
from study_bot.models import DocType, DocumentMeta, IngestResult
from study_bot.store.embeddings import Embedder
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore

logger = logging.getLogger(__name__)

_WEEK_DIR = re.compile(r"^week[_\- ]?(\d+)$", re.IGNORECASE)
_WEEK_IN_NAME = re.compile(r"(?<![a-z])week[\s_\-]*(\d+)", re.IGNORECASE)
_DOC_TYPE_HINTS: list[tuple[str, DocType]] = [
    ("slide", DocType.SLIDES),
    ("lecture", DocType.SLIDES),
    ("paper", DocType.PAPER),
    ("reading", DocType.READING),
    ("note", DocType.NOTES),
    ("transcript", DocType.TRANSCRIPT),
]
_DOC_TYPE_BY_EXTENSION = {
    ".pptx": DocType.SLIDES,
    ".md": DocType.NOTES,
    ".markdown": DocType.NOTES,
    ".txt": DocType.NOTES,
}


def file_sha256(path: Path) -> str:
    """SHA-256 of the file contents."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def doc_id_for(source_file: str) -> str:
    """Stable document ID derived from the source path, so a changed file keeps its ID."""
    return hashlib.sha1(source_file.encode()).hexdigest()[:16]


def slugify(name: str) -> str:
    """Folder or module name to a slug: 'Big Data and Mining' -> 'big-data-and-mining'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def infer_module_week(path: Path, raw_dir: Path) -> tuple[str | None, int | None]:
    """Module and week from the path.

    Under the raw folder the first folder is the module (slugified). The week comes from a
    `week_<nn>` folder, or failing that from "week N" in the file name.
    """
    resolved = path.resolve()
    under_raw = resolved.is_relative_to(raw_dir.resolve())
    parts = resolved.relative_to(raw_dir.resolve()).parts[:-1] if under_raw else path.parts[:-1]

    module = parts[0] if under_raw and parts else None
    week = None
    for i, part in enumerate(parts):
        match = _WEEK_DIR.match(part)
        if match:
            week = int(match.group(1))
            if module is None and i > 0:
                module = parts[i - 1]
            break
    if week is None and (match := _WEEK_IN_NAME.search(path.stem)):
        week = int(match.group(1))
    return (slugify(module) if module else None), week


def infer_doc_type(path: Path) -> DocType:
    """Guess the doc type from the file name and its two parent folders, then the extension."""
    names = [p.lower() for p in path.parts[-3:]]
    for name in reversed(names):
        for hint, doc_type in _DOC_TYPE_HINTS:
            if hint in name:
                return doc_type
    if is_media(path):
        return DocType.TRANSCRIPT
    return _DOC_TYPE_BY_EXTENSION.get(path.suffix.lower(), DocType.READING)


class IngestionPipeline:
    """Ingests files into the vector store and registry."""

    def __init__(
        self,
        settings: Settings,
        embedder: Embedder,
        store: VectorStore,
        registry: Registry,
        transcriber: Transcriber | None = None,
        image_transcriber: ImageTranscriber | None = None,
    ) -> None:
        self.settings = settings
        self.embedder = embedder
        self.store = store
        self.registry = registry
        self.transcriber = transcriber
        self.image_transcriber = image_transcriber

    def ingest_path(
        self,
        path: Path,
        module: str | None = None,
        week: int | None = None,
        doc_type: DocType | None = None,
    ) -> list[IngestResult]:
        """Ingest a file, or every supported file under a folder (recursively)."""
        if path.is_dir():
            exts = supported_extensions()
            files = sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in exts)
        else:
            files = [path]
        return [self.ingest_file(f, module, week, doc_type) for f in files]

    def ingest_file(
        self,
        path: Path,
        module: str | None = None,
        week: int | None = None,
        doc_type: DocType | None = None,
        force: bool = False,
    ) -> IngestResult:
        """Ingest one file. Explicit module/week/doc_type override values inferred from the path.

        `force` re-processes the file even if its hash is unchanged (e.g. after a loader update).
        """
        source_file = self._source_name(path)
        try:
            return self._ingest(path, source_file, module, week, doc_type, force)
        except Exception as exc:  # one bad file must not stop a folder ingest
            logger.exception("Failed to ingest %s", path)
            return IngestResult(source_file=source_file, status="failed", error=str(exc))

    def _ingest(
        self,
        path: Path,
        source_file: str,
        module: str | None,
        week: int | None,
        doc_type: DocType | None,
        force: bool = False,
    ) -> IngestResult:
        inferred_module, inferred_week = infer_module_week(path, self.settings.raw_dir)
        module = slugify(module) if module else inferred_module
        if not module:
            raise ValueError(
                "Module unknown: pass --module or place the file under data/raw/<module>/"
            )
        file_hash = file_sha256(path)
        doc_id = doc_id_for(source_file)
        existing = self.registry.get_document(doc_id)
        if existing and existing.file_hash == file_hash and not force:
            return IngestResult(
                source_file=source_file, status="skipped", chunks=existing.chunk_count
            )

        doc = DocumentMeta(
            doc_id=doc_id,
            source_file=source_file,
            module=module,
            week=week if week is not None else inferred_week,
            doc_type=doc_type or infer_doc_type(path),
            file_hash=file_hash,
        )
        loader = get_loader(path, self.transcriber, file_hash, self.image_transcriber)
        segments = clean_segments(loader.load(path))
        chunks = chunk_segments(
            segments,
            doc,
            self.settings.chunk_size_tokens,
            self.settings.chunk_overlap_tokens,
            self.embedder.count_tokens,
        )
        if not chunks:
            if is_media(path):
                hint = "no speech found"
            elif is_image(path):
                hint = "OCR returned no text"
            else:
                hint = "scanned PDF? OCR isn't supported yet"
            raise ValueError(f"No extractable text ({hint})")

        embeddings = self.embedder.embed_documents([c.text for c in chunks])
        self.store.delete_document(doc_id)
        self.store.add(chunks, embeddings)
        self.registry.upsert_document(doc, chunk_count=len(chunks))
        status = "replaced" if existing else "added"
        logger.info("%s %s (%d chunks)", status, source_file, len(chunks))
        return IngestResult(source_file=source_file, status=status, chunks=len(chunks))

    def delete(self, doc_id: str) -> bool:
        """Remove a document's chunks and registry record."""
        self.store.delete_document(doc_id)
        return self.registry.delete_document(doc_id)

    def _source_name(self, path: Path) -> str:
        """Path relative to the data dir (or cwd) when possible, with forward slashes."""
        resolved = path.resolve()
        for base in (self.settings.data_dir.resolve(), Path.cwd().resolve()):
            if resolved.is_relative_to(base):
                return resolved.relative_to(base).as_posix()
        return resolved.as_posix()
