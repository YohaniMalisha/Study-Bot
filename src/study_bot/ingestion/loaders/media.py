"""Audio/video loader: transcribe (cached), then group speech into ~90-second segments.

Whisper's own segments are only a few seconds long. Because chunks never cross a segment
boundary, using them directly would make tiny, context-poor chunks; grouping them into
windows of about 90 seconds (~200 words) gives chunks with enough context and still lets an
answer cite a precise timestamp range.
"""

from pathlib import Path

from study_bot.ingestion.transcribe import Transcriber, TranscriptSegment
from study_bot.models import Location, RawSegment

WINDOW_SECONDS = 90.0


def group_segments(
    segments: list[TranscriptSegment], window: float = WINDOW_SECONDS
) -> list[RawSegment]:
    """Merge consecutive speech segments into windows of at most `window` seconds."""
    grouped: list[RawSegment] = []
    current: list[TranscriptSegment] = []
    for seg in segments:
        if current and seg.end - current[0].start > window:
            grouped.append(_to_raw(current))
            current = []
        current.append(seg)
    if current:
        grouped.append(_to_raw(current))
    return grouped


def _to_raw(segments: list[TranscriptSegment]) -> RawSegment:
    text = " ".join(s.text for s in segments)
    return RawSegment(
        text=text, location=Location(start_time=segments[0].start, end_time=segments[-1].end)
    )


class MediaLoader:
    """Turns a recording into timestamped text segments via the (caching) transcriber."""

    def __init__(self, transcriber: Transcriber, file_hash: str) -> None:
        self.transcriber = transcriber
        self.file_hash = file_hash

    def load(self, path: Path) -> list[RawSegment]:
        """Return ~90-second speech windows with start/end times in seconds."""
        transcript = self.transcriber.transcribe(path, self.file_hash)
        return group_segments(transcript.segments)
