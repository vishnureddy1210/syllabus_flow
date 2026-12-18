import hashlib
import io
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.core.config import settings

MAX_DOCX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB
MAX_ZIP_DECOMPRESSION_RATIO = 100.0

ALLOWED_EXTENSIONS_BY_TYPE: dict[str, set[str]] = {
    "pdf": {".pdf"},
    "docx": {".docx"},
    "doc": {".doc"},
    "png": {".png"},
    "jpeg": {".jpg", ".jpeg"},
}


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails size, magic-byte, or safety checks."""


@dataclass(frozen=True)
class ValidatedDocument:
    file_type: str
    content_type: str
    file_size_bytes: int
    sha256: str


def _validate_docx_zip(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            infos = zf.infolist()
            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise DocumentValidationError(
                    "DOCX archive exceeds maximum safe uncompressed size"
                )
            if len(data) > 0 and total_uncompressed > 10 * 1024 * 1024:
                ratio = total_uncompressed / len(data)
                if ratio > MAX_ZIP_DECOMPRESSION_RATIO:
                    raise DocumentValidationError(
                        "DOCX archive decompression ratio exceeds safe limit"
                    )
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise DocumentValidationError("ZIP archive is not a valid DOCX document")
    except zipfile.BadZipFile as exc:
        raise DocumentValidationError("Corrupted DOCX/ZIP archive") from exc


def _detect_magic_type(data: bytes) -> tuple[str, str]:
    if data.startswith(b"%PDF"):
        return "pdf", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg", "image/jpeg"
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        return "doc", "application/msword"
    if data.startswith(b"PK\x03\x04"):
        _validate_docx_zip(data)
        return (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    raise DocumentValidationError(
        "Unsupported file type. Allowed formats: PDF, DOCX, DOC, PNG, JPEG."
    )


def validate_upload(
    filename: str,
    data: bytes,
    max_upload_mb: int | None = None,
) -> ValidatedDocument:
    """Validate file size, non-empty content, magic bytes, zip-bomb safety, and extension."""
    if not data:
        raise DocumentValidationError("Uploaded file is empty (0 bytes)")

    limit_mb = max_upload_mb if max_upload_mb is not None else settings.MAX_UPLOAD_MB
    max_bytes = limit_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise DocumentValidationError(
            f"File size ({len(data)} bytes) exceeds maximum allowed limit of {limit_mb} MB"
        )

    file_type, content_type = _detect_magic_type(data)

    ext = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    if ext and ext not in ALLOWED_EXTENSIONS_BY_TYPE[file_type]:
        raise DocumentValidationError(
            f"File extension '{ext}' does not match detected file content ('{file_type}')"
        )

    sha256 = hashlib.sha256(data).hexdigest()
    return ValidatedDocument(
        file_type=file_type,
        content_type=content_type,
        file_size_bytes=len(data),
        sha256=sha256,
    )
