import shutil
from pathlib import Path

import pytest

from study_bot.config import Settings
from study_bot.ingestion.pipeline import (
    IngestionPipeline,
    infer_doc_type,
    infer_module_week,
    slugify,
)
from study_bot.models import DocType
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore
from tests.conftest import StubEmbedder


@pytest.fixture
def pipeline(settings: Settings, embedder: StubEmbedder) -> IngestionPipeline:
    return IngestionPipeline(
        settings, embedder, VectorStore(settings.chroma_dir), Registry(settings.db_path)
    )


@pytest.fixture
def raw_pdf(settings: Settings, sample_pdf: Path) -> Path:
    target = settings.raw_dir / "deep-learning" / "week_03" / "lecture.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    return target


def test_infer_module_week_from_raw_path(settings: Settings) -> None:
    path = settings.raw_dir / "deep-learning" / "week_03" / "x.pdf"
    assert infer_module_week(path, settings.raw_dir) == ("deep-learning", 3)
    assert infer_module_week(settings.raw_dir / "nlp" / "x.pdf", settings.raw_dir) == ("nlp", None)


def test_infer_module_week_from_folder_names_and_file_name(settings: Settings) -> None:
    raw = settings.raw_dir
    path = raw / "Big Data and Mining" / "Slides" / "Intro - week 2.pdf"
    assert infer_module_week(path, raw) == ("big-data-and-mining", 2)
    assert infer_module_week(raw / "ML" / "Slides" / "Topic 01.pdf", raw) == ("ml", None)
    assert infer_module_week(raw / "ML" / "week_04" / "x - week 9.pdf", raw) == ("ml", 4)
    assert infer_module_week(raw / "ML" / "midweek 3.pdf", raw) == ("ml", None)


def test_slugify() -> None:
    assert slugify("Applied Data Programming") == "applied-data-programming"
    assert slugify("  NLP & LLMs (2026) ") == "nlp-llms-2026"


def test_infer_doc_type() -> None:
    assert infer_doc_type(Path("dl/week_01/Lecture 1 slides.pdf")) == DocType.SLIDES
    assert infer_doc_type(Path("dl/papers/attention.pdf")) == DocType.PAPER
    assert infer_doc_type(Path("dl/week_01/chapter.pdf")) == DocType.READING


def test_ingest_adds_chunks_with_inferred_metadata(
    pipeline: IngestionPipeline, raw_pdf: Path
) -> None:
    [result] = pipeline.ingest_path(raw_pdf.parent.parent)
    assert result.status == "added" and result.chunks >= 3
    [doc] = pipeline.registry.list_documents()
    assert (doc.module, doc.week, doc.doc_type) == ("deep-learning", 3, DocType.SLIDES)
    assert doc.source_file == "raw/deep-learning/week_03/lecture.pdf"
    assert pipeline.store.count(doc.doc_id) == result.chunks


def test_reingest_unchanged_file_is_skipped(pipeline: IngestionPipeline, raw_pdf: Path) -> None:
    first = pipeline.ingest_file(raw_pdf)
    second = pipeline.ingest_file(raw_pdf)
    assert second.status == "skipped"
    assert pipeline.store.count() == first.chunks


def test_changed_file_replaces_old_chunks(
    pipeline: IngestionPipeline, raw_pdf: Path, tmp_path: Path
) -> None:
    import pymupdf

    pipeline.ingest_file(raw_pdf)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "Only one new sentence about dropout.")
    doc.save(raw_pdf)
    result = pipeline.ingest_file(raw_pdf)
    assert result.status == "replaced" and result.chunks == 1
    assert pipeline.store.count() == 1


def test_explicit_metadata_overrides_path(pipeline: IngestionPipeline, raw_pdf: Path) -> None:
    pipeline.ingest_file(raw_pdf, module="ML", week=9, doc_type=DocType.NOTES)
    [doc] = pipeline.registry.list_documents()
    assert (doc.module, doc.week, doc.doc_type) == ("ml", 9, DocType.NOTES)


def test_missing_module_fails_cleanly(pipeline: IngestionPipeline, sample_pdf: Path) -> None:
    result = pipeline.ingest_file(sample_pdf)
    assert result.status == "failed" and "Module unknown" in (result.error or "")


def test_delete_removes_chunks_and_record(pipeline: IngestionPipeline, raw_pdf: Path) -> None:
    pipeline.ingest_file(raw_pdf)
    [doc] = pipeline.registry.list_documents()
    assert pipeline.delete(doc.doc_id)
    assert pipeline.store.count() == 0 and pipeline.registry.list_documents() == []


def test_usage_log(settings: Settings) -> None:
    reg = Registry(settings.db_path)
    reg.log_usage("m", "qa", 100, 20, "ok")
    reg.log_usage("m", "qa", 0, 0, "rate_limited")
    today = reg.usage_today()
    assert (today.requests, today.input_tokens, today.output_tokens, today.rate_limited) == (
        2,
        100,
        20,
        1,
    )


def test_ingest_pptx_docx_md_end_to_end(pipeline: IngestionPipeline, settings: Settings) -> None:
    from tests.conftest import FIXTURES

    folder = settings.raw_dir / "big-data"
    folder.mkdir(parents=True)
    for name in ("sample.pptx", "sample.docx", "sample.md"):
        shutil.copy(FIXTURES / name, folder / name)
    results = pipeline.ingest_path(folder)
    assert [r.status for r in results] == ["added"] * 3, results
    types = {
        d.source_file.rsplit(".", 1)[-1]: d.doc_type for d in pipeline.registry.list_documents()
    }
    assert types == {"docx": DocType.READING, "md": DocType.NOTES, "pptx": DocType.SLIDES}
    slides = pipeline.store.query(
        pipeline.embedder.embed_query("Tukey EDA 1977"), k=10, where={"doc_type": "slides"}
    )
    assert sorted({r.chunk.location.slide for r in slides}) == [1, 2]
    assert any("Speaker notes: Tukey" in r.chunk.text for r in slides)
