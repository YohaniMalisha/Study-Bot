"""Regenerate the tiny test fixtures: `uv run python tests/fixtures/make_fixtures.py`."""

from pathlib import Path

import pymupdf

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


if __name__ == "__main__":
    make_sample_pdf(HERE / "sample.pdf")
