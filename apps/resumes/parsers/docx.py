import logging

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .base import ParseError

logger = logging.getLogger(__name__)


def extract_docx_text(fileobj) -> str:
    """Extract text from a DOCX in document order, including tables and the page header.

    Many CV templates lay out columns as table cells, so each cell is emitted on its own
    (merged cells, which python-docx repeats, are emitted once).
    """
    try:
        doc = Document(fileobj)
    except Exception as exc:
        logger.warning("DOCX parsing failed: %s", exc)
        raise ParseError("We couldn't read this Word file. It may be damaged.") from exc

    lines: list[str] = []
    for section in doc.sections[:1]:
        lines.extend(p.text for p in section.header.paragraphs)

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            lines.append(Paragraph(child, doc).text)
        elif tag == "tbl":
            lines.extend(_table_lines(Table(child, doc)))
    return "\n".join(lines)


def _table_lines(table: Table) -> list[str]:
    lines: list[str] = []
    seen_cells: set[int] = set()
    for row in table.rows:
        for cell in row.cells:
            if id(cell._tc) in seen_cells:
                continue
            seen_cells.add(id(cell._tc))
            lines.extend(p.text for p in cell.paragraphs)
    return lines
