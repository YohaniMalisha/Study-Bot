"""Word loader using python-docx; one segment per (approximate) page.

.docx files don't store page numbers. Word records where pages broke the last time it laid
out the document (`lastRenderedPageBreak`), plus any manual page breaks, so we count those.
Files never opened in Word (e.g. generated ones) come out as a single page 1.
"""

from collections.abc import Iterator
from pathlib import Path

import docx
from docx.document import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from study_bot.models import Location, RawSegment


def _blocks(document: Document) -> Iterator[Paragraph | Table]:
    """Paragraphs and tables in body order."""
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _page_breaks(paragraph: Paragraph) -> int:
    """Rendered and manual page breaks inside a paragraph."""
    rendered = len(paragraph._element.findall(".//" + qn("w:lastRenderedPageBreak")))
    manual = sum(1 for br in paragraph._element.iter(qn("w:br")) if br.get(qn("w:type")) == "page")
    return rendered + manual


class DocxLoader:
    """Extracts paragraphs and tables, grouped by approximate page number."""

    def load(self, path: Path) -> list[RawSegment]:
        """Return one segment per approximate page with text."""
        pages: dict[int, list[str]] = {}
        page = 1
        for block in _blocks(docx.Document(str(path))):
            if isinstance(block, Paragraph):
                page += _page_breaks(block)
                text = block.text.strip()
                if text and block.style is not None and block.style.name.startswith("Heading"):
                    text = f"\n{text}\n"  # keep headings as their own sentence
            else:
                rows = [" | ".join(c.text.strip() for c in row.cells) for row in block.rows]
                text = "\n".join(r for r in rows if r.strip(" |"))
            if text.strip():
                pages.setdefault(page, []).append(text)
        return [
            RawSegment(text="\n".join(lines), location=Location(page=number))
            for number, lines in sorted(pages.items())
        ]
