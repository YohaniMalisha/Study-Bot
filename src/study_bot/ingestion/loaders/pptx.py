"""PowerPoint loader using python-pptx; one segment per slide, including speaker notes."""

from collections.abc import Iterator
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.base import BaseShape

from study_bot.models import Location, RawSegment


def _shape_texts(shape: BaseShape) -> Iterator[str]:
    """Text from a shape, recursing into groups and reading tables row by row."""
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for child in shape.shapes:
            yield from _shape_texts(child)
    elif getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                yield " | ".join(cells)
    elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        for paragraph in shape.text_frame.paragraphs:
            text = "".join(run.text for run in paragraph.runs).strip()
            if text:
                yield text


class PptxLoader:
    """Extracts each slide's text (title first) and speaker notes, keeping 1-based slide numbers."""

    def load(self, path: Path) -> list[RawSegment]:
        """Return one segment per slide that has any text."""
        segments: list[RawSegment] = []
        for number, slide in enumerate(Presentation(str(path)).slides, start=1):
            title_shape = slide.shapes.title
            lines = list(_shape_texts(title_shape)) if title_shape is not None else []
            title_id = title_shape.shape_id if title_shape is not None else None
            for shape in slide.shapes:  # shape objects are new proxies on each access: compare IDs
                if shape.shape_id != title_id:
                    lines.extend(_shape_texts(shape))
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame
                if notes is not None and notes.text.strip():
                    lines.append(f"Speaker notes: {notes.text.strip()}")
            # Bullet points rarely end with a full stop; adding one keeps the sentence splitter
            # from merging every bullet on a slide into one long "sentence".
            text = "\n".join(line if line[-1] in ".!?:" else f"{line}." for line in lines)
            if text.strip():
                segments.append(RawSegment(text=text, location=Location(slide=number)))
        return segments
