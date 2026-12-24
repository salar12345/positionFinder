import logging

from django.conf import settings
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams

from .base import ParseError

logger = logging.getLogger(__name__)


def extract_pdf_text(fileobj) -> str:
    """Extract text from a PDF. pdfminer's layout analysis keeps two-column CVs readable."""
    try:
        return extract_text(fileobj, maxpages=settings.RESUME_MAX_PDF_PAGES, laparams=LAParams())
    except Exception as exc:
        if "password" in type(exc).__name__.lower() or "encrypt" in type(exc).__name__.lower():
            raise ParseError(
                "This PDF is password-protected. Please upload an unprotected file."
            ) from exc
        logger.warning("PDF parsing failed: %s", exc)
        raise ParseError("We couldn't read this PDF. It may be damaged.") from exc
