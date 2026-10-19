from pathlib import Path
from unittest.mock import MagicMock

import pytest

from study_bot.ingestion.cleaner import clean_segments, normalise_whitespace
from study_bot.ingestion.image_transcriber import ImageTranscriber
from study_bot.ingestion.loaders.image import ImageLoader
from study_bot.ingestion.loaders.pdf import PdfLoader
from study_bot.ingestion.router import UnsupportedFileType, get_loader, is_image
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


# ---------------------------------------------------------------------------
# Image OCR tests
# ---------------------------------------------------------------------------

SAMPLE_PNG = FIXTURES / "sample_handwriting.png"


def _make_image_transcriber(transcribed_text: str, tmp_path: Path) -> ImageTranscriber:
    """ImageTranscriber backed by a mock Gemini client."""
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = transcribed_text
    mock_response.usage_metadata = None
    mock_client.models.generate_content.return_value = mock_response
    return ImageTranscriber(mock_client, "gemini-2.0-flash", tmp_path / "transcripts")


def test_image_loader_returns_single_segment(tmp_path: Path) -> None:
    transcriber = _make_image_transcriber("Gradient descent minimises loss.", tmp_path)
    loader = ImageLoader(transcriber, "abc123")
    segments = loader.load(SAMPLE_PNG)
    assert len(segments) == 1
    assert segments[0].text == "Gradient descent minimises loss."
    assert segments[0].location.page == 1


def test_image_transcriber_caches_to_disk(tmp_path: Path) -> None:
    transcriber = _make_image_transcriber("Cached text.", tmp_path)
    transcriber.transcribe(SAMPLE_PNG, "hash1")
    # Call again — client should only be called once
    transcriber.transcribe(SAMPLE_PNG, "hash1")
    assert transcriber._client.models.generate_content.call_count == 1


def test_image_transcriber_reads_cache_on_second_run(tmp_path: Path) -> None:
    transcripts_dir = tmp_path / "transcripts"
    transcripts_dir.mkdir()
    cache_file = transcripts_dir / "hash2_ocr.txt"
    cache_file.write_text("Pre-cached transcript.", encoding="utf-8")

    mock_client = MagicMock()
    transcriber = ImageTranscriber(mock_client, "gemini-2.0-flash", transcripts_dir)
    result = transcriber.transcribe(SAMPLE_PNG, "hash2")
    assert result == "Pre-cached transcript."
    mock_client.models.generate_content.assert_not_called()


def test_router_recognises_image_extensions(tmp_path: Path) -> None:
    from study_bot.ingestion.router import IMAGE_EXTENSIONS, supported_extensions
    assert IMAGE_EXTENSIONS <= supported_extensions()
    assert is_image(tmp_path / "notes.png")
    assert is_image(tmp_path / "PHOTO.JPG")
    assert not is_image(tmp_path / "notes.pdf")


def test_router_rejects_image_without_transcriber(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFileType, match="Image OCR is not available"):
        get_loader(tmp_path / "scan.png")


def test_router_returns_image_loader_with_transcriber(tmp_path: Path) -> None:
    from study_bot.ingestion.loaders.image import ImageLoader
    transcriber = _make_image_transcriber("hello", tmp_path)
    loader = get_loader(tmp_path / "scan.png", image_transcriber=transcriber, file_hash="xyz")
    assert isinstance(loader, ImageLoader)
