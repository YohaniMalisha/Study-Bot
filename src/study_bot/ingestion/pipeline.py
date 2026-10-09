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
from study_bot.ingestion.router import get_loader, supported_extensions
from study_bot.models import DocType, DocumentMeta, IngestResult
from study_bot.store.embeddings import Embedder
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore

logger = logging.getLogger(__name__)

_WEEK_DIR = re.compile(r"^week[_\- ]?(\d+)$", re.IGNORECASE)
_DOC_TYPE_HINTS: list[tuple[str, DocType]] = [
    ("slide", DocType.SLIDES),
    ("lecture", DocType.SLIDES),
    ("paper", DocType.PAPER),
    ("reading", DocType.READING),
    ("note", DocType.NOTES),
    ("transcript", DocType.TRANSCRIPT),
]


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


def infer_module_week(path: Path, raw_dir: Path) -> tuple[str | None, int | None]:
    """Read `<module>/week_<nn>/` from a path under the raw data folder."""
    try:
        parts = path.resolve().relative_to(raw_dir.resolve()).parts[:-1]
    except ValueError:
        parts = path.parts[:-1]
    week = None
    module = None
    for i, part in enumerate(parts):
        match = _WEEK_DIR.match(part)
        if match:
            week = int(match.group(1))
            module = parts[i - 1] if i > 0 else None
            break
    if module is None and path.resolve().is_relative_to(raw_dir.resolve()) and parts:
        module = parts[0]
    return module, week


def infer_doc_type(path: Path) -> DocType:
    """Guess the doc type from the file name and its two parent folders; default `reading`."""
    names = [p.lower() for p in path.parts[-3:]]
    for name in reversed(names):
        for hint, doc_type in _DOC_TYPE_HINTS:
            if hint in name:
                return doc_type
    return DocType.READING


class IngestionPipeline:
    """Ingests files into the vector store and registry."""

    def __init__(
        self, settings: Settings, embedder: Embedder, store: VectorStore, registry: Registry
    ) -> None:
        self.settings = settings
        self.embedder = embedder
        self.store = store
        self.registry = registry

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
    ) -> IngestResult:
        """Ingest one file. Explicit module/week/doc_type override values inferred from the path."""
        source_file = self._source_name(path)
        try:
            return self._ingest(path, source_file, module, week, doc_type)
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
    ) -> IngestResult:
        inferred_module, inferred_week = infer_module_week(path, self.settings.raw_dir)
        module = module or inferred_module
        if not module:
            raise ValueError(
                "Module unknown: pass --module or place the file under data/raw/<module>/"
            )
        file_hash = file_sha256(path)
        doc_id = doc_id_for(source_file)
        existing = self.registry.get_document(doc_id)
        if existing and existing.file_hash == file_hash:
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
        segments = clean_segments(get_loader(path).load(path))
        chunks = chunk_segments(
            segments,
            doc,
            self.settings.chunk_size_tokens,
            self.settings.chunk_overlap_tokens,
            self.embedder.count_tokens,
        )
        if not chunks:
            raise ValueError("No extractable text (scanned PDF? OCR is not supported yet)")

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
