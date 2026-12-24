"""Build real PDF/DOCX files in memory for tests (no binary fixtures in the repo)."""

import io
import zipfile

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT = "Helvetica"
_DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _font() -> str:
    """Use a Unicode TTF if available so bullets and dashes survive; else Helvetica."""
    global _FONT
    if _FONT == "Helvetica":
        try:
            pdfmetrics.registerFont(TTFont("DejaVu", _DEJAVU))
            _FONT = "DejaVu"
        except Exception:
            pass
    return _FONT


def _ascii(line: str) -> str:
    return line.replace("•", "-").replace("·", "|").replace("—", "-").replace("–", "-")


def build_pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)  # same input → same bytes
    font = _font()
    width, height = A4
    y = height - 50
    for line in lines:
        if y < 50:
            c.showPage()
            y = height - 50
        c.setFont(font, 10)
        c.drawString(50, y, line if font != "Helvetica" else _ascii(line))
        y -= 14
    c.save()
    return buf.getvalue()


def build_two_column_pdf(left: list[str], right: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)  # same input → same bytes
    font = _font()
    _, height = A4
    for x, lines in ((40, left), (230, right)):
        y = height - 50
        for line in lines:
            c.setFont(font, 10)
            c.drawString(x, y, line if font != "Helvetica" else _ascii(line))
            y -= 14
    c.save()
    return buf.getvalue()


def build_docx(lines: list[str]) -> bytes:
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_docx_table(left: list[str], right: list[str]) -> bytes:
    doc = Document()
    table = doc.add_table(rows=1, cols=2)
    for cell, lines in zip(table.rows[0].cells, (left, right), strict=True):
        cell.paragraphs[0].text = lines[0]
        for line in lines[1:]:
            cell.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_sample(sample: dict) -> tuple[bytes, str]:
    """Return (file_bytes, filename) for a sample from samples.py."""
    layout = sample["layout"]
    if layout == "pdf":
        return build_pdf(sample["lines"]), f"{sample['id']}.pdf"
    if layout == "pdf_two_column":
        return build_two_column_pdf(sample["left"], sample["right"]), f"{sample['id']}.pdf"
    if layout == "docx":
        return build_docx(sample["lines"]), f"{sample['id']}.docx"
    if layout == "docx_table":
        return build_docx_table(sample["left"], sample["right"]), f"{sample['id']}.docx"
    raise ValueError(layout)


def build_zip_bomb_docx(uncompressed_bytes: int) -> bytes:
    """A tiny 'DOCX' whose contents expand to `uncompressed_bytes`."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", "<w:document/>")
        zf.writestr("filler.bin", b"\0" * uncompressed_bytes)
    return buf.getvalue()
