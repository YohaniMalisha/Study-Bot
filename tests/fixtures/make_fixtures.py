"""Regenerate the tiny test fixtures: `uv run python tests/fixtures/make_fixtures.py`."""

from pathlib import Path

import docx
import pymupdf
from docx.enum.text import WD_BREAK
from pptx import Presentation
from pptx.util import Inches

HERE = Path(__file__).parent

PAGES = [
    "Backpropagation computes the gradient of the loss with respect to every weight. "
    "It applies the chain rule layer by layer, from the output back to the input.",
    "Gradient descent updates each weight by subtracting the learning rate times the gradient. "
    "A learning rate that is too large makes training diverge.",
    "Attention lets a model weigh every input token when producing each output token. "
    "Transformers stack self-attention layers instead of recurrence.",
]


def make_sample_pdf(path: Path) -> None:
    """Three-page lecture PDF with a repeated header and a numbered footer."""
    doc = pymupdf.open()
    for number, body in enumerate(PAGES, start=1):
        page = doc.new_page()
        page.insert_text((72, 50), "Deep Learning - Lecture 3", fontsize=10)
        page.insert_textbox(pymupdf.Rect(72, 100, 520, 400), body, fontsize=12)
        page.insert_text((72, 800), f"Page {number}", fontsize=10)
    doc.save(path)


def make_sample_pptx(path: Path) -> None:
    """Three slides: bullets + notes, a table inside a group, and an image-only (empty) slide."""
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Exploratory Data Analysis"
    body = slide.placeholders[1].text_frame
    body.text = "Summarise the main characteristics of a dataset"
    body.add_paragraph().text = "Use plots to find outliers"
    slide.notes_slide.notes_text_frame.text = "Tukey introduced EDA in 1977."

    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Summary statistics"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    for (r, c), text in {
        (0, 0): "Mean",
        (0, 1): "Average value",
        (1, 0): "Median",
        (1, 1): "Middle value",
    }.items():
        table.cell(r, c).text = text
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(
        Inches(1), Inches(4), Inches(3), Inches(1)
    ).text_frame.text = "Grouped box text"

    prs.slides.add_slide(prs.slide_layouts[6])  # blank slide, no text
    prs.save(path)


def make_sample_docx(path: Path) -> None:
    """Two pages separated by a manual page break, with a heading and a table."""
    document = docx.Document()
    document.add_heading("Big Data", level=1)
    document.add_paragraph("Big data is described by volume, velocity and variety.")
    document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    document.add_paragraph("Data mining finds patterns in large datasets.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Volume"
    table.rows[0].cells[1].text = "Amount of data"
    document.save(path)


def make_sample_md(path: Path) -> None:
    """Short Markdown notes."""
    path.write_text(
        "# Revision notes\n\nOverfitting means the model memorises noise.\n\n"
        "- Use regularisation to reduce it.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    make_sample_pdf(HERE / "sample.pdf")
    make_sample_pptx(HERE / "sample.pptx")
    make_sample_docx(HERE / "sample.docx")
    make_sample_md(HERE / "sample.md")
