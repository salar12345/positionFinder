"""File → plain text. Each parser raises ParseError with a message safe to show the user."""

from .base import ParseError
from .docx import extract_docx_text
from .pdf import extract_pdf_text

__all__ = ["ParseError", "extract_docx_text", "extract_pdf_text"]
