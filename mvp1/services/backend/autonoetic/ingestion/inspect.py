"""Upload validation: identify the real file type from its bytes and check it is acceptable.

MVP 1 accepts text-based PDF, DOCX and TXT; MVP 2 adds ``.eml`` emails as the fallback when Gmail
is not connected (REQ-4.5-12, A17). The type comes from the content (magic bytes and structure),
never from the client's Content-Type, and must agree with the file extension. An ``.eml`` must
read as an RFC 5322 message; a ``.txt`` that happens to look like one stays text.

* Scanned PDFs and images return ``ocr_not_enabled`` until OCR is activated in MVP 4. They are
  never stored or indexed as empty documents.
* Spoofed, executable, macro-enabled and unknown formats return ``unsupported_media_type``.
* Oversized files and documents over the page limit return ``payload_too_large``.
* Corrupt, encrypted and zip-bomb files return ``validation_failed``.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from enum import StrEnum

from autonoetic_contracts.errors import ErrorCode
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from autonoetic.email import EmailParseError, from_eml

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # Spec §16.2
MAX_PAGES = 500  # text PDF or DOCX
SCAN_SAMPLE_PAGES = 3
MIN_TEXT_CHARS_PER_PAGE = 20
MAX_DOCX_UNCOMPRESSED = 300 * 1024 * 1024
MAX_DOCX_RATIO = 100  # uncompressed / compressed

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT_MIME = "text/plain"
EML_MIME = "message/rfc822"
# Google Sheets exported from Drive (MVP2 4). Not accepted as an upload.
CSV_MIME = "text/csv"
# A Gmail message as stored by the connector (MVP2 5): the kept ``format=full`` resource as
# JSON, read by ``email.from_gmail``. Not accepted as an upload.
GMAIL_MIME = "application/vnd.autonoetic.gmail-message+json"

_IMAGE_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
    (b"GIF8", "image/gif"),
    (b"BM", "image/bmp"),
)
_BINARY_MAGIC = (
    b"MZ",
    b"\x7fELF",
    b"\xca\xfe\xba\xbe",
    b"Rar!",
    b"7z\xbc\xaf",
    b"\x1f\x8b",
    b"\xd0\xcf\x11\xe0",
)
_EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".eml": "eml"}
_PAGES_TAG = re.compile(rb"<Pages>(\d+)</Pages>")


class FileKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    EML = "eml"
    CSV = "csv"  # Drive Sheets export only
    GMAIL = "gmail"  # Gmail messages only


class UploadRejectedError(Exception):
    """An upload that must not be stored. ``status`` and ``code`` become the problem response."""

    def __init__(self, status: int, code: ErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Inspection:
    kind: FileKind
    mime: str
    page_count: int | None
    filename: str


def safe_filename(name: str | None) -> str:
    """Base name only, no control characters or path separators, at most 255 characters."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in base if ch.isprintable()).strip().strip(".")
    return cleaned[:255] or "upload"


def _extension_kind(filename: str) -> str | None:
    lower = filename.lower()
    for ext, kind in _EXTENSIONS.items():
        if lower.endswith(ext):
            return kind
    return None


def _unsupported(detail: str) -> UploadRejectedError:
    return UploadRejectedError(415, ErrorCode.UNSUPPORTED_MEDIA_TYPE, detail)


def inspect_upload(data: bytes, filename: str | None) -> Inspection:
    name = safe_filename(filename)
    if len(data) == 0:
        raise UploadRejectedError(422, ErrorCode.VALIDATION_FAILED, "the file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRejectedError(
            413, ErrorCode.PAYLOAD_TOO_LARGE, "files must be 50 MB or smaller"
        )
    for magic, mime in _IMAGE_MAGIC:
        if data.startswith(magic):
            raise UploadRejectedError(
                422, ErrorCode.OCR_NOT_ENABLED, f"{mime} needs OCR, which is not enabled yet"
            )
    declared = _extension_kind(name)
    if declared is None:
        raise _unsupported("only .pdf, .docx, .txt and .eml files are supported")

    if data.startswith(b"%PDF-"):
        actual = FileKind.PDF
    elif data.startswith(b"PK\x03\x04"):
        actual = FileKind.DOCX
    elif any(data.startswith(m) for m in _BINARY_MAGIC):
        raise _unsupported("this file is not a supported document")
    else:
        actual = FileKind.EML if declared == FileKind.EML.value else FileKind.TXT
    if actual.value != declared:
        raise _unsupported(f"the file content is {actual.value}, not {declared}")

    if actual is FileKind.PDF:
        return Inspection(actual, PDF_MIME, _inspect_pdf(data), name)
    if actual is FileKind.DOCX:
        return Inspection(actual, DOCX_MIME, _inspect_docx(data), name)
    if actual is FileKind.EML:
        _inspect_eml(data)
        return Inspection(actual, EML_MIME, None, name)
    _inspect_txt(data)
    return Inspection(actual, TXT_MIME, None, name)


def _inspect_eml(data: bytes) -> None:
    """Text, readable as an RFC 5322 message. Each part declares its own charset (an 8-bit
    Latin-1 body is valid), so the whole file is not required to be UTF-8."""
    if b"\x00" in data:
        raise _unsupported("this file is binary, not an email")
    try:
        from_eml(data)
    except EmailParseError as exc:
        raise UploadRejectedError(
            422, ErrorCode.VALIDATION_FAILED, "the file is not a readable email (.eml)"
        ) from exc


def _inspect_pdf(data: bytes) -> int:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise UploadRejectedError(
                422, ErrorCode.VALIDATION_FAILED, "password-protected PDFs are not supported"
            )
        pages = len(reader.pages)
        if pages == 0:
            raise UploadRejectedError(422, ErrorCode.VALIDATION_FAILED, "the PDF has no pages")
        if pages > MAX_PAGES:
            raise UploadRejectedError(
                413, ErrorCode.PAYLOAD_TOO_LARGE, f"PDFs must have at most {MAX_PAGES} pages"
            )
        sample = [reader.pages[i] for i in range(min(SCAN_SAMPLE_PAGES, pages))]
        has_text = any(
            len((page.extract_text() or "").strip()) >= MIN_TEXT_CHARS_PER_PAGE for page in sample
        )
        has_images = any(_page_has_image(page) for page in sample)
    except UploadRejectedError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as exc:
        raise UploadRejectedError(
            422, ErrorCode.VALIDATION_FAILED, "the PDF could not be read"
        ) from exc
    if not has_text and has_images:
        raise UploadRejectedError(
            422, ErrorCode.OCR_NOT_ENABLED, "this looks like a scanned PDF; OCR is not enabled yet"
        )
    return pages


def _page_has_image(page: object) -> bool:
    try:
        resources = page["/Resources"]  # type: ignore[index]
        xobjects = resources.get("/XObject") if resources else None
        if not xobjects:
            return False
        return any(obj.get_object().get("/Subtype") == "/Image" for obj in xobjects.values())
    except (KeyError, AttributeError, TypeError):
        return False


def _inspect_docx(data: bytes) -> int | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            names = {info.filename for info in infos}
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise _unsupported("this archive is not a Word document")
            uncompressed = sum(info.file_size for info in infos)
            compressed = max(1, sum(info.compress_size for info in infos))
            if uncompressed > MAX_DOCX_UNCOMPRESSED or uncompressed / compressed > MAX_DOCX_RATIO:
                raise UploadRejectedError(
                    422, ErrorCode.VALIDATION_FAILED, "the document expands to an unsafe size"
                )
            content_types = archive.read("[Content_Types].xml")
            if b"macroEnabled" in content_types or "word/vbaProject.bin" in names:
                raise _unsupported("macro-enabled Word documents are not supported")
            pages = None
            if "docProps/app.xml" in names:
                match = _PAGES_TAG.search(archive.read("docProps/app.xml"))
                pages = int(match.group(1)) if match else None
    except UploadRejectedError:
        raise
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise UploadRejectedError(
            422, ErrorCode.VALIDATION_FAILED, "the Word document could not be read"
        ) from exc
    if pages is not None and pages > MAX_PAGES:
        raise UploadRejectedError(
            413, ErrorCode.PAYLOAD_TOO_LARGE, f"documents must have at most {MAX_PAGES} pages"
        )
    return pages


def _inspect_txt(data: bytes) -> None:
    """Accept UTF-8 (with or without BOM) and UTF-16 with a BOM; reject binary content."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise _unsupported("the text file is not valid UTF-16") from exc
    else:
        if b"\x00" in data:
            raise _unsupported("this file is binary, not text")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    sample = text[:10000]
    printable = sum(ch.isprintable() or ch in "\r\n\t" for ch in sample)
    if sample and printable / len(sample) < 0.95:
        raise _unsupported("this file is binary, not text")
