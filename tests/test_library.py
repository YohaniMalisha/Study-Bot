import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from study_bot.config import Settings
from study_bot.container import Container
from study_bot.models import ReadingListEntry, ReadingStatus
from study_bot.services.library import LibraryService, safe_filename, safe_folder
from study_bot.ui import layout
from tests.conftest import StubEmbedder

APP = str(Path(layout.__file__).parent / "app.py")


@pytest.fixture
def container(settings: Settings) -> Container:
    c = Container(settings)
    c.embedder = StubEmbedder()
    return c


@pytest.fixture
def library(container: Container) -> LibraryService:
    return container.library


def test_safe_names() -> None:
    assert safe_filename("C:\\Users\\me\\Lecture: 1?.pdf") == "Lecture_ 1_.pdf"
    assert safe_filename("../../evil.pdf") == "evil.pdf"
    assert safe_folder("  Machine   Learning: II ") == "Machine Learning II"
    with pytest.raises(ValueError):
        safe_folder("???")


def test_add_file_saves_and_ingests(library: LibraryService, sample_pdf: Path) -> None:
    result = library.add_file("Big Data and Mining", "Lecture 1.pdf", sample_pdf.read_bytes())
    assert result.status == "added" and result.chunks >= 3
    saved = library.settings.raw_dir / "Big Data and Mining" / "Lecture 1.pdf"
    assert saved.is_file()
    [module] = library.modules()
    assert (module.slug, module.folder) == ("big-data-and-mining", "Big Data and Mining")
    assert module.documents[0].source_file == "raw/Big Data and Mining/Lecture 1.pdf"


def test_same_name_upload_is_skipped_or_replaced(library: LibraryService, sample_pdf: Path) -> None:
    data = sample_pdf.read_bytes()
    library.add_file("ML", "a.pdf", data)
    assert library.add_file("ML", "a.pdf", data).status == "skipped"
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "A different single sentence about dropout.")
    assert library.add_file("ML", "a.pdf", doc.tobytes()).status == "replaced"


def test_rejects_unsupported_type(library: LibraryService) -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        library.add_file("ML", "virus.exe", b"x")


def test_reingest_forces_processing(library: LibraryService, sample_pdf: Path) -> None:
    library.add_file("ML", "a.pdf", sample_pdf.read_bytes())
    [doc] = library.registry.list_documents()
    result = library.reingest(doc.doc_id)
    assert result.status == "replaced"


def test_delete_removes_index_and_file(library: LibraryService, sample_pdf: Path) -> None:
    library.add_file("ML", "a.pdf", sample_pdf.read_bytes())
    [doc] = library.registry.list_documents()
    library.delete(doc.doc_id)
    assert library.registry.list_documents() == []
    assert library.pipeline.store.count() == 0
    assert not (library.settings.raw_dir / "ML" / "a.pdf").exists()
    assert [m.folder for m in library.modules()] == ["ML"]  # empty folder still offered


def test_delete_can_keep_file(library: LibraryService, sample_pdf: Path) -> None:
    library.add_file("ML", "a.pdf", sample_pdf.read_bytes())
    [doc] = library.registry.list_documents()
    library.delete(doc.doc_id, delete_file=False)
    assert (library.settings.raw_dir / "ML" / "a.pdf").exists()


def test_modules_use_existing_folder_names(library: LibraryService, sample_pdf: Path) -> None:
    target = library.settings.raw_dir / "Applied Data Programmimg" / "Slides" / "x - week 2.pdf"
    target.parent.mkdir(parents=True)
    shutil.copy(sample_pdf, target)
    library.pipeline.ingest_file(target)
    [module] = library.modules()
    assert module.folder == "Applied Data Programmimg"
    assert module.slug == "applied-data-programmimg"


def _make_entry(module: str, title: str, url: str = "https://arxiv.org/abs/1234") -> ReadingListEntry:
    return ReadingListEntry(
        entry_id=f"test-{title[:8]}",
        module=module,
        title=title,
        url=url,
        provider="arXiv",
        added_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def test_reading_list_add_and_list(library: LibraryService) -> None:
    reg = library.registry
    entry = _make_entry("ml", "Attention Is All You Need")
    reg.add_reading_list_entry(entry)
    results = reg.list_reading_list()
    assert len(results) == 1
    assert results[0].title == "Attention Is All You Need"
    assert results[0].status == ReadingStatus.TO_READ


def test_reading_list_update_status(library: LibraryService) -> None:
    reg = library.registry
    entry = _make_entry("ml", "BERT")
    reg.add_reading_list_entry(entry)
    reg.update_reading_list_status(entry.entry_id, ReadingStatus.READ)
    [updated] = reg.list_reading_list()
    assert updated.status == ReadingStatus.READ


def test_reading_list_update_notes(library: LibraryService) -> None:
    reg = library.registry
    entry = _make_entry("ml", "GPT-3")
    reg.add_reading_list_entry(entry)
    reg.update_reading_list_notes(entry.entry_id, "Key paper on few-shot learning.")
    [updated] = reg.list_reading_list()
    assert updated.notes == "Key paper on few-shot learning."


def test_reading_list_remove(library: LibraryService) -> None:
    reg = library.registry
    entry = _make_entry("ml", "Dropout")
    reg.add_reading_list_entry(entry)
    reg.remove_reading_list_entry(entry.entry_id)
    assert reg.list_reading_list() == []


def test_reading_list_filter_by_module(library: LibraryService) -> None:
    reg = library.registry
    reg.add_reading_list_entry(_make_entry("ml", "Paper A"))
    reg.add_reading_list_entry(_make_entry("nlp", "Paper B"))
    assert len(reg.list_reading_list("ml")) == 1
    assert reg.list_reading_list("ml")[0].title == "Paper A"


def test_reading_list_idempotent_add(library: LibraryService) -> None:
    reg = library.registry
    entry = _make_entry("ml", "Stable Diffusion")
    reg.add_reading_list_entry(entry)
    reg.add_reading_list_entry(entry)  # second insert should be ignored
    assert len(reg.list_reading_list()) == 1


def test_files_page_lists_reingests_and_deletes(
    container: Container, sample_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(layout, "get_container", lambda: container)
    container.library.add_file("Deep Learning", "Lecture 3.pdf", sample_pdf.read_bytes())
    [doc] = container.registry.list_documents()

    at = AppTest.from_file(APP, default_timeout=30)
    at.switch_page("pages/2_Files.py").run()
    assert not at.exception, at.exception
    assert any(e.label.startswith("📘 Deep Learning · 1 file") for e in at.expander)
    assert at.selectbox[0].options == ["📘 Deep Learning", "＋ New module…"]
    assert any("Lecture 3" in m.value for m in at.markdown)

    at.button(key=f"re-{doc.doc_id}").click().run()
    assert any("replaced" in s.value for s in at.success)

    assert at.button(key=f"del-{doc.doc_id}").disabled
    at.checkbox(key=f"cf-{doc.doc_id}").check().run()
    at.button(key=f"del-{doc.doc_id}").click().run()
    assert not at.exception
    assert container.registry.list_documents() == []
    assert any("No documents yet" in i.value for i in at.info)
