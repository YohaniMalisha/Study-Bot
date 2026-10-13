"""Transcription and the media loader with a fake Whisper model (one slow test is real)."""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from study_bot.config import Settings
from study_bot.ingestion.loaders.media import group_segments
from study_bot.ingestion.pipeline import IngestionPipeline, infer_doc_type
from study_bot.ingestion.router import UnsupportedFileType, get_loader
from study_bot.ingestion.transcribe import Transcriber, TranscriptSegment
from study_bot.models import DocType
from study_bot.store.registry import Registry
from study_bot.store.vector_store import VectorStore
from tests.conftest import FIXTURES, StubEmbedder

SPEECH = [
    (0.0, 4.0, "Today we look at backpropagation."),
    (4.0, 9.5, "It uses the chain rule to compute gradients."),
    (60.0, 70.0, "Gradient descent then updates the weights."),
    (95.0, 101.0, "Next week we cover attention."),
]


class FakeWhisper:
    """Stands in for faster_whisper.WhisperModel and counts calls."""

    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: str, **kwargs):
        self.calls += 1
        segments = (SimpleNamespace(start=s, end=e, text=f" {t} ") for s, e, t in SPEECH)
        return segments, SimpleNamespace(language="en", duration=101.0)


@pytest.fixture
def fake_model() -> FakeWhisper:
    return FakeWhisper()


@pytest.fixture
def transcriber(settings: Settings, fake_model: FakeWhisper) -> Transcriber:
    return Transcriber(
        "small",
        settings.transcripts_dir,
        model_factory=lambda name: fake_model,
        decoder=lambda path: path,
    )


def test_transcribe_caches_by_hash(transcriber: Transcriber, fake_model: FakeWhisper) -> None:
    audio = FIXTURES / "sample.wav"
    first = transcriber.transcribe(audio, "hash1")
    assert [s.text for s in first.segments][0] == "Today we look at backpropagation."
    assert first.language == "en" and fake_model.calls == 1
    assert (transcriber.cache_dir / "hash1.json").is_file()

    again = Transcriber(
        "small", transcriber.cache_dir, model_factory=lambda n: fake_model, decoder=str
    )
    assert again.transcribe(audio, "hash1") == first
    assert fake_model.calls == 1  # never transcribed twice
    transcriber.transcribe(audio, "hash2")
    assert fake_model.calls == 2  # a changed file is transcribed again


def test_group_segments_into_windows() -> None:
    segments = [TranscriptSegment(start=s, end=e, text=t) for s, e, t in SPEECH]
    grouped = group_segments(segments, window=90)
    assert [(g.location.start_time, g.location.end_time) for g in grouped] == [
        (0.0, 70.0),
        (95.0, 101.0),
    ]
    assert grouped[0].text.startswith("Today we look at backpropagation. It uses")
    assert grouped[0].location.label() == "0:00-1:10"


def test_media_needs_transcriber() -> None:
    with pytest.raises(UnsupportedFileType, match="Transcription"):
        get_loader(Path("lecture.mp3"))
    assert infer_doc_type(Path("dl/lecture.mp4")) == DocType.SLIDES  # name hint wins
    assert infer_doc_type(Path("dl/week1.m4a")) == DocType.TRANSCRIPT


def test_ingest_recording_end_to_end(settings: Settings, transcriber: Transcriber) -> None:
    pipeline = IngestionPipeline(
        settings,
        StubEmbedder(),
        VectorStore(settings.chroma_dir),
        Registry(settings.db_path),
        transcriber,
    )
    target = settings.raw_dir / "deep-learning" / "week1.wav"
    target.parent.mkdir(parents=True)
    shutil.copy(FIXTURES / "sample.wav", target)

    result = pipeline.ingest_file(target)
    assert result.status == "added" and result.chunks == 2
    [doc] = pipeline.registry.list_documents()
    assert doc.doc_type == DocType.TRANSCRIPT
    hits = pipeline.store.query(StubEmbedder().embed_query("chain rule gradients"), k=1)
    assert hits[0].chunk.location.start_time == 0.0 and hits[0].chunk.location.end_time == 70.0


@pytest.mark.slow
def test_real_whisper_transcribes_speech(tmp_path: Path) -> None:
    transcriber = Transcriber("tiny", tmp_path)
    transcript = transcriber.transcribe(FIXTURES / "sample.wav", "real")
    text = " ".join(s.text for s in transcript.segments).lower()
    assert "chain rule" in text and transcript.segments[0].start < 2


def test_decode_audio_returns_16k_mono_floats() -> None:
    from study_bot.ingestion.transcribe import SAMPLE_RATE, decode_audio

    samples = decode_audio(FIXTURES / "sample.wav")
    assert samples.dtype.name == "float32" and samples.ndim == 1
    assert 2 < len(samples) / SAMPLE_RATE < 10  # a few seconds of speech
    assert 0 < abs(samples).max() <= 1.0


def test_transcript_to_text() -> None:
    from study_bot.ingestion.transcribe import Transcript, format_timestamp

    transcript = Transcript(
        file_hash="h",
        source_name="Lecture 3.mp4",
        model="small",
        duration=3725.0,
        segments=[TranscriptSegment(start=75, end=80, text="Backpropagation.")],
    )
    assert transcript.to_text() == (
        "Transcript of Lecture 3.mp4 (1:02:05)\n\n[1:15] Backpropagation.\n"
    )
    assert format_timestamp(5) == "0:05"


def test_library_finds_transcript_and_files_page_shows_it(
    settings: Settings, transcriber: Transcriber, monkeypatch: pytest.MonkeyPatch
) -> None:
    from streamlit.testing.v1 import AppTest

    from study_bot.container import Container
    from study_bot.ui import layout

    container = Container(settings)
    container.embedder = StubEmbedder()
    container.transcriber = transcriber
    container.library.add_file("Deep Learning", "week1.wav", (FIXTURES / "sample.wav").read_bytes())
    container.library.add_file("Deep Learning", "notes.md", (FIXTURES / "sample.md").read_bytes())
    docs = {d.source_file.rsplit("/", 1)[-1]: d for d in container.registry.list_documents()}

    transcript = container.library.transcript(docs["week1.wav"].doc_id)
    assert (
        transcript is not None
        and "[0:00] Today we look at backpropagation." in transcript.to_text()
    )
    assert container.library.transcript(docs["notes.md"].doc_id) is None

    monkeypatch.setattr(layout, "get_container", lambda: container)
    at = AppTest.from_file(str(Path(layout.__file__).parent / "app.py"), default_timeout=30)
    at.switch_page("pages/2_Files.py").run()
    keys = {b.key for b in at.button}
    assert f"tr-{docs['week1.wav'].doc_id}" in keys
    assert f"tr-{docs['notes.md'].doc_id}" not in keys  # only recordings have transcripts
    at.button(key=f"tr-{docs['week1.wav'].doc_id}").click().run()
    assert not at.exception, at.exception
    assert "Today we look at backpropagation." in at.code[0].value
