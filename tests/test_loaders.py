from pathlib import Path

import pytest

from study_bot.ingestion.cleaner import clean_segments, normalise_whitespace
from study_bot.ingestion.loaders.pdf import PdfLoader
from study_bot.ingestion.router import UnsupportedFileType, get_loader
from study_bot.models import Location, RawSegment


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
