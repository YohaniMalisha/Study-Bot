import pytest

from study_bot.ingestion.chunker import chunk_segments, chunk_text, split_sentences
from study_bot.models import DocType, DocumentMeta, Location, RawSegment
from tests.conftest import word_count


def _doc() -> DocumentMeta:
    return DocumentMeta(
        doc_id="doc1",
        source_file="dl/week_03/lec.pdf",
        module="dl",
        week=3,
        doc_type=DocType.SLIDES,
        file_hash="abc",
    )


def test_split_sentences_keeps_closing_quotes_and_paragraphs() -> None:
    text = 'He said "stop." Then it stopped! Did it?\n\nNew para here'
    assert split_sentences(text) == [
        'He said "stop."',
        "Then it stopped!",
        "Did it?",
        "New para here",
    ]


def test_split_sentences_does_not_split_decimals() -> None:
    assert split_sentences("The rate was 0.01 here. Next one.") == [
        "The rate was 0.01 here.",
        "Next one.",
    ]


def test_chunks_respect_size_and_never_split_sentences() -> None:
    sentences = [f"Sentence number {i} has exactly seven words." for i in range(10)]
    chunks = chunk_text(" ".join(sentences), chunk_size=20, overlap=0, count=word_count)
    assert all(word_count(c) <= 20 for c in chunks)
    rebuilt = split_sentences(" ".join(chunks))
    assert rebuilt == sentences


def test_chunks_overlap_by_whole_sentences() -> None:
    sentences = [f"Sentence {i} is here now." for i in range(6)]  # 5 words each
    chunks = chunk_text(" ".join(sentences), chunk_size=15, overlap=5, count=word_count)
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert split_sentences(prev)[-1] == split_sentences(nxt)[0]


def test_overlong_sentence_is_hard_split() -> None:
    long = " ".join(["word"] * 50)
    chunks = chunk_text(long, chunk_size=20, overlap=0, count=word_count)
    assert [word_count(c) for c in chunks] == [20, 20, 10]


def test_overlap_must_be_smaller_than_size() -> None:
    with pytest.raises(ValueError):
        chunk_text("Hi.", chunk_size=10, overlap=10, count=word_count)


def test_chunk_segments_keeps_location_and_never_crosses_pages() -> None:
    segments = [
        RawSegment(text="Page one text. More of it.", location=Location(page=1)),
        RawSegment(text="Page two text.", location=Location(page=2)),
    ]
    chunks = chunk_segments(segments, _doc(), chunk_size=100, overlap=10, count=word_count)
    assert [(c.location.page, c.text) for c in chunks] == [
        (1, "Page one text. More of it."),
        (2, "Page two text."),
    ]
    assert [c.chunk_index for c in chunks] == [0, 1]
    assert chunks[1].chunk_id == "doc1-1"
    meta = chunks[0].to_metadata()
    assert meta["page"] == 1 and meta["module"] == "dl" and meta["doc_type"] == "slides"
