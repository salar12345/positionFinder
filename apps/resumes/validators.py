"""Validate uploaded resume files. Uploads are untrusted: check real type, size and zip size."""

import zipfile
from pathlib import PurePath

from django.conf import settings
from django.core.exceptions import ValidationError

PDF = "pdf"
DOCX = "docx"
CONTENT_TYPES = {
    PDF: "application/pdf",
    DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_DOCX_ENTRIES = 1000


def validate_resume_file(uploaded) -> str:
    """Return "pdf" or "docx", or raise ValidationError with a user-facing message."""
    ext = PurePath(uploaded.name or "").suffix.lower()
    if ext not in (".pdf", ".docx"):
        raise ValidationError("Please upload a PDF or DOCX file.")
    if uploaded.size > settings.RESUME_MAX_UPLOAD_BYTES:
        mb = settings.RESUME_MAX_UPLOAD_BYTES // (1024 * 1024)
        raise ValidationError(f"The file is too large. The maximum size is {mb} MB.")
    if uploaded.size == 0:
        raise ValidationError("The file is empty.")

    uploaded.seek(0)
    head = uploaded.read(8)
    uploaded.seek(0)

    if ext == ".pdf":
        if not head.startswith(b"%PDF-"):
            raise ValidationError("This file is not a valid PDF.")
        return PDF

    if not head.startswith(b"PK\x03\x04"):
        raise ValidationError("This file is not a valid DOCX document.")
    try:
        with zipfile.ZipFile(uploaded) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
            uncompressed = sum(i.file_size for i in infos)
    except zipfile.BadZipFile as exc:
        raise ValidationError("This file is not a valid DOCX document.") from exc
    finally:
        uploaded.seek(0)
    if "word/document.xml" not in names:
        raise ValidationError("This file is not a valid DOCX document.")
    if len(infos) > MAX_DOCX_ENTRIES or uncompressed > settings.RESUME_MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ValidationError("This DOCX file is too large to process.")
    return DOCX
