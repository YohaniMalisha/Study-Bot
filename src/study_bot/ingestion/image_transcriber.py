"""Transcribes handwritten or printed images to text using Gemini Vision."""

import logging
from pathlib import Path
from typing import Any

from study_bot.llm.base import LLMError, RateLimitError, UsageLogger

logger = logging.getLogger(__name__)

_OCR_PROMPT_FILE = Path(__file__).parent.parent / "llm" / "prompts" / "ocr.md"

_IMAGE_MIME_TYPES: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}


def _ocr_prompt() -> str:
    return _OCR_PROMPT_FILE.read_text(encoding="utf-8")


class ImageTranscriber:
    """OCRs images to text using Gemini Vision; results are cached to disk.

    Mirrors the Transcriber class for audio: one API call per image, result
    cached in data/transcripts/<hash>_ocr.txt so the same image is never
    re-processed.
    """

    def __init__(
        self,
        client: Any,
        model: str,
        transcripts_dir: Path,
        usage_logger: UsageLogger | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._transcripts_dir = transcripts_dir
        self._log_usage = usage_logger or (lambda *args: None)

    def transcribe(self, path: Path, file_hash: str) -> str:
        """Return the text transcription of `path`, reading from the disk cache when available."""
        cache_file = self._transcripts_dir / f"{file_hash}_ocr.txt"
        if cache_file.exists():
            logger.debug("OCR cache hit: %s", path.name)
            return cache_file.read_text(encoding="utf-8")

        text = self._call_gemini(path)
        self._transcripts_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(text, encoding="utf-8")
        logger.info("OCR complete: %s (%d chars)", path.name, len(text))
        return text

    def _call_gemini(self, path: Path) -> str:
        """Send the image to Gemini Vision and return the transcribed text."""
        from google.genai import errors, types

        suffix = path.suffix.lower()
        mime_type = _IMAGE_MIME_TYPES.get(suffix, "image/jpeg")
        image_bytes = path.read_bytes()

        contents = [
            types.Content(
                role="user",
                parts=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                    types.Part(text=_ocr_prompt()),
                ],
            )
        ]
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=contents,
            )
        except errors.APIError as exc:
            if exc.code == 429 or getattr(exc, "status", None) == "RESOURCE_EXHAUSTED":
                self._log_usage(self._model, "ocr", 0, 0, "rate_limited")
                raise RateLimitError(
                    "Gemini free-tier limit reached during OCR. Try again in a minute."
                ) from exc
            self._log_usage(self._model, "ocr", 0, 0, "error")
            raise LLMError(f"Gemini OCR failed ({exc.code}): {exc.message}") from exc

        meta = getattr(response, "usage_metadata", None)
        in_tok = getattr(meta, "prompt_token_count", 0) or 0
        out_tok = getattr(meta, "candidates_token_count", 0) or 0
        self._log_usage(self._model, "ocr", in_tok, out_tok, "ok")

        text = getattr(response, "text", None)
        if not text:
            raise LLMError("Gemini OCR returned an empty response.")
        return text
