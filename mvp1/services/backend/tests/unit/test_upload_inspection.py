"""Upload validation against the robustness files (no database)."""

import pytest
from autonoetic_contracts.errors import ErrorCode

from autonoetic.ingestion.inspect import (
    DOCX_MIME,
    MAX_UPLOAD_BYTES,
    PDF_MIME,
    TXT_MIME,
    UploadRejectedError,
    inspect_upload,
    safe_filename,
)
from tests import docs_fixtures as f


@pytest.mark.parametrize(
    ("data", "name", "mime", "pages"),
    [
        (f.text_pdf(), "syllabus.pdf", PDF_MIME, 1),
        (f.text_pdf(pages=3), "SYLLABUS.PDF", PDF_MIME, 3),
        (f.blank_pdf(2), "empty.pdf", PDF_MIME, 2),  # accepted; parsing marks it not searchable
        (f.docx(), "charter.docx", DOCX_MIME, None),
        (f.docx(pages=12), "charter.docx", DOCX_MIME, 12),
        (f.TXT_UTF8, "note.txt", TXT_MIME, None),
        (f.TXT_UTF16, "roman-urdu.txt", TXT_MIME, None),
    ],
)
def test_accepted_documents(data: bytes, name: str, mime: str, pages: int | None) -> None:
    result = inspect_upload(data, name)
    assert (result.mime, result.page_count) == (mime, pages)


@pytest.mark.parametrize(
    ("data", "name", "status", "code"),
    [
        (f.scanned_pdf(), "scan.pdf", 422, ErrorCode.OCR_NOT_ENABLED),
        (f.PNG, "photo.png", 422, ErrorCode.OCR_NOT_ENABLED),
        (f.JPEG, "receipt.pdf", 422, ErrorCode.OCR_NOT_ENABLED),  # image whatever the name
        (f.plain_zip(), "report.pdf", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),  # spoofed
        (f.text_pdf(), "report.docx", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),  # extension mismatch
        (f.EXE, "notes.txt", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),
        (f.TXT_BINARY, "data.txt", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),
        (f.plain_zip(), "archive.docx", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),
        (f.docx(macro=True), "macro.docx", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),
        (f.TXT_UTF8, "notes.md", 415, ErrorCode.UNSUPPORTED_MEDIA_TYPE),  # not a product format
        (f.corrupt_pdf(), "broken.pdf", 422, ErrorCode.VALIDATION_FAILED),
        (f.encrypted_pdf(), "locked.pdf", 422, ErrorCode.VALIDATION_FAILED),
        (f.docx_bomb(), "bomb.docx", 422, ErrorCode.VALIDATION_FAILED),
        (f.blank_pdf(501), "huge.pdf", 413, ErrorCode.PAYLOAD_TOO_LARGE),
        (f.docx(pages=501), "huge.docx", 413, ErrorCode.PAYLOAD_TOO_LARGE),
        (b"", "empty.txt", 422, ErrorCode.VALIDATION_FAILED),
    ],
)
def test_rejected_documents(data: bytes, name: str, status: int, code: ErrorCode) -> None:
    with pytest.raises(UploadRejectedError) as info:
        inspect_upload(data, name)
    assert (info.value.status, info.value.code) == (status, code)


def test_oversized_file_is_rejected() -> None:
    with pytest.raises(UploadRejectedError) as info:
        inspect_upload(b"a" * (MAX_UPLOAD_BYTES + 1), "big.txt")
    assert info.value.status == 413


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        ("C:\\Users\\x\\notes.txt", "notes.txt"),
        ("a\x00b.pdf", "ab.pdf"),
        ("", "upload"),
    ],
)
def test_safe_filename(raw: str, clean: str) -> None:
    assert safe_filename(raw) == clean
