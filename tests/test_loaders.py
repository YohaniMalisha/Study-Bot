from pathlib import Path

import pytest

from study_bot.ingestion.cleaner import clean_segments, normalise_whitespace
from study_bot.ingestion.loaders.pdf import PdfLoader
from study_bot.ingestion.router import UnsupportedFileType, get_loader
from study_bot.models import Location, RawSegment
from tests.conftest import FIXTURES


def test_pdf_loader_keeps_page_numbers(sample_pdf: Path) -> None:
    segments = PdfLoader().load(sample_pdf)
    assert [s.location.page for s in segments] == [1, 2, 3]
    assert "Backpropagation" in segments[0].text
    assert "Attention" in segments[2].text


def test_router_picks_pdf_loader_case_insensitively(tmp_path: Path) -> None:
    assert isinstance(get_loader(tmp_path / "LECTURE.PDF"), PdfLoader)


def test_router_rejects_unknown_extension(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFileType):
        get_loader(tmp_path / "file.xyz")


def test_cleaner_removes_repeated_header_and_footer(sample_pdf: Path) -> None:
    cleaned = clean_segments(PdfLoader().load(sample_pdf))
    assert len(cleaned) == 3
    for seg in cleaned:
        assert "Lecture 3" not in seg.text
        assert "Page" not in seg.text
    assert [s.location.page for s in cleaned] == [1, 2, 3]


def test_cleaner_keeps_headers_when_too_few_pages() -> None:
    segs = [RawSegment(text="Title\nBody one", location=Location(page=1))]
    assert clean_segments(segs)[0].text == "Title Body one"


def test_normalise_whitespace_joins_hyphenation_and_keeps_paragraphs() -> None:
    text = "Back-\npropagation   uses\nthe chain rule.\n\n\nNew  paragraph."
    assert normalise_whitespace(text) == "Backpropagation uses the chain rule.\n\nNew paragraph."


def test_pptx_loader_slides_tables_groups_and_notes() -> None:
    from study_bot.ingestion.loaders.pptx import PptxLoader

    segments = PptxLoader().load(FIXTURES / "sample.pptx")
    assert [s.location.slide for s in segments] == [1, 2]  # blank slide 3 skipped
    first, second = (s.text for s in segments)
    assert first.startswith("Exploratory Data Analysis.")
    assert first.count("Exploratory Data Analysis") == 1  # title not duplicated
    assert "Use plots to find outliers." in first
    assert "Speaker notes: Tukey introduced EDA in 1977." in first
    assert "Mean | Average value." in second and "Grouped box text." in second


def test_docx_loader_pages_headings_and_tables() -> None:
    from study_bot.ingestion.loaders.docx import DocxLoader

    segments = DocxLoader().load(FIXTURES / "sample.docx")
    assert [s.location.page for s in segments] == [1, 2]
    assert "Big Data" in segments[0].text and "velocity" in segments[0].text
    assert "Volume | Amount of data" in segments[1].text


def test_text_loader_reads_markdown_and_cp1252(tmp_path: Path) -> None:
    from study_bot.ingestion.loaders.text import TextLoader

    [segment] = TextLoader().load(FIXTURES / "sample.md")
    assert "Overfitting" in segment.text and segment.location.label() == ""
    legacy = tmp_path / "old.txt"
    legacy.write_bytes("caf\xe9 notes".encode("cp1252"))
    assert TextLoader().load(legacy)[0].text == "café notes"
    (tmp_path / "empty.txt").write_text("  \n")
    assert TextLoader().load(tmp_path / "empty.txt") == []


def test_router_supports_all_formats() -> None:
    from study_bot.ingestion.router import UnsupportedFileType, get_loader, supported_extensions

    assert {".pdf", ".pptx", ".docx", ".md", ".txt"} <= supported_extensions()
    with pytest.raises(UnsupportedFileType):
        get_loader(Path("x.xlsx"))
