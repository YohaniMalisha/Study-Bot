"""Local speech-to-text with faster-whisper; transcripts are cached so no file is done twice.

The cache key is the file's SHA-256, so renaming or moving a recording doesn't trigger a new
transcription, and changing the recording does.
"""

import json
import logging
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel

if TYPE_CHECKING:
    import numpy as np

logger = logging.getLogger(__name__)


class TranscriptSegment(BaseModel):
    """One timed piece of speech."""

    start: float
    end: float
    text: str


class Transcript(BaseModel):
    """A cached transcript of one recording."""

    file_hash: str
    source_name: str
    model: str
    language: str | None = None
    duration: float | None = None
    segments: list[TranscriptSegment]

    def to_text(self) -> str:
        """Readable transcript: a header, then one '[m:ss] text' line per segment."""
        header = f"Transcript of {self.source_name}"
        if self.duration:
            header += f" ({format_timestamp(self.duration)})"
        lines = [f"[{format_timestamp(s.start)}] {s.text}" for s in self.segments]
        return "\n".join([header, "", *lines]) + "\n"


def format_timestamp(seconds: float) -> str:
    """75 -> '1:15', 3725 -> '1:02:05'."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


class SpeechModel(Protocol):
    """The part of faster_whisper.WhisperModel we use (stubbed in tests)."""

    def transcribe(self, audio: Any, **kwargs: Any) -> tuple[Iterable[Any], Any]: ...


class Transcriber:
    """Transcribes audio/video on the CPU, caching results as JSON in `cache_dir`."""

    def __init__(
        self,
        model_name: str,
        cache_dir: Path,
        model_factory: Callable[[str], SpeechModel] | None = None,
        decoder: Callable[[Path], Any] | None = None,
    ) -> None:
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model_factory = model_factory or _load_whisper
        self._model: SpeechModel | None = None
        self._decode = decoder or decode_audio

    def transcribe(self, path: Path, file_hash: str) -> Transcript:
        """Return the cached transcript, or transcribe the file and cache it."""
        cache_file = self.cache_dir / f"{file_hash}.json"
        if cache_file.is_file():
            logger.info("Using cached transcript for %s", path.name)
            return Transcript.model_validate_json(cache_file.read_text(encoding="utf-8"))

        logger.info(
            "Transcribing %s with Whisper '%s' (this can take a while)", path.name, self.model_name
        )
        if self._model is None:
            self._model = self._model_factory(self.model_name)
        audio = self._decode(path)
        raw_segments, info = self._model.transcribe(audio, beam_size=5, vad_filter=True)
        segments = []
        for s in raw_segments:  # a generator: transcription happens while iterating
            text = s.text.strip()
            if text:
                segments.append(TranscriptSegment(start=s.start, end=s.end, text=text))
                logger.debug("%.0fs: %s", s.end, text)
        transcript = Transcript(
            file_hash=file_hash,
            source_name=path.name,
            model=self.model_name,
            language=getattr(info, "language", None),
            duration=getattr(info, "duration", None),
            segments=segments,
        )
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(transcript.model_dump(), indent=1), encoding="utf-8")
        logger.info("Transcribed %s: %d segments", path.name, len(segments))
        return transcript


SAMPLE_RATE = 16_000  # Whisper expects 16 kHz mono


def decode_audio(path: Path) -> "np.ndarray":
    """Decode any audio/video file to 16 kHz mono float32 samples with PyAV.

    faster-whisper has its own decoder, but it passes an option that PyAV 15+ removed, so we
    decode here and hand Whisper the samples directly.
    """
    import av
    import numpy as np

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    with av.open(str(path), mode="r") as container:
        if not container.streams.audio:
            raise ValueError(f"No audio track in {path.name}")
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):  # flush
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def _load_whisper(model_name: str) -> SpeechModel:
    """Load faster-whisper on the CPU with int8 weights (fast and small; no GPU needed)."""
    from faster_whisper import WhisperModel

    return WhisperModel(model_name, device="cpu", compute_type="int8")
