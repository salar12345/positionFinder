"""Upload validation and file parsing (untrusted input)."""

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.resumes.parsers import ParseError, extract_docx_text, extract_pdf_text
from apps.resumes.validators import validate_resume_file
from tests.resumes.builders import build_docx, build_docx_table, build_pdf, build_zip_bomb_docx


def upload(name, data):
    return SimpleUploadedFile(name, data)


class TestValidation:
    def test_valid_pdf_and_docx(self):
        assert validate_resume_file(upload("cv.pdf", build_pdf(["hi"]))) == "pdf"
        assert validate_resume_file(upload("cv.DOCX", build_docx(["hi"]))) == "docx"

    @pytest.mark.parametrize(
        "name,data,message",
        [
            ("cv.txt", b"hello", "PDF or DOCX"),
            ("cv.doc", b"\xd0\xcf\x11\xe0", "PDF or DOCX"),
            ("cv.pdf", b"MZ\x90\x00 not a pdf", "not a valid PDF"),
            ("cv.docx", b"%PDF-1.4 pdf renamed", "not a valid DOCX"),
            ("cv.docx", b"PK\x03\x04 broken zip", "not a valid DOCX"),
            ("cv.pdf", b"", "empty"),
        ],
    )
    def test_rejected(self, name, data, message):
        with pytest.raises(ValidationError, match=message):
            validate_resume_file(upload(name, data))

    def test_zip_without_word_document_rejected(self):
        buf = io.BytesIO()
        import zipfile

        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("hello.txt", "hi")
        with pytest.raises(ValidationError, match="not a valid DOCX"):
            validate_resume_file(upload("cv.docx", buf.getvalue()))

    @override_settings(RESUME_MAX_UPLOAD_BYTES=1000)
    def test_too_large(self):
        with pytest.raises(ValidationError, match="too large"):
            validate_resume_file(upload("cv.pdf", b"%PDF-" + b"x" * 2000))

    @override_settings(RESUME_MAX_DOCX_UNCOMPRESSED_BYTES=1_000_000)
    def test_zip_bomb(self):
        data = build_zip_bomb_docx(5_000_000)
        assert len(data) < 100_000  # tiny on disk...
        with pytest.raises(ValidationError, match="too large to process"):
            validate_resume_file(upload("cv.docx", data))


class TestParsers:
    def test_pdf(self):
        text = extract_pdf_text(io.BytesIO(build_pdf(["Jane Doe", "Python Developer"])))
        assert "Jane Doe" in text and "Python Developer" in text

    def test_broken_pdf(self):
        with pytest.raises(ParseError, match="couldn't read this PDF"):
            extract_pdf_text(io.BytesIO(b"%PDF-1.4\n garbage"))

    def test_docx_paragraphs_and_tables_in_order(self):
        text = extract_docx_text(io.BytesIO(build_docx_table(["Left A", "Left B"], ["Right"])))
        assert text.split("\n")[-3:] == ["Left A", "Left B", "Right"]

    def test_broken_docx(self):
        with pytest.raises(ParseError):
            extract_docx_text(io.BytesIO(b"PK\x03\x04 nope"))
