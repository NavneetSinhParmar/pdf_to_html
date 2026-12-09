"""File upload validation and secure temporary file management."""

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import re
import tempfile
from typing import AsyncIterator, Optional, Tuple

from fastapi import UploadFile

from app.core.config import Settings
from app.core.exceptions import (
    EmptyFileError,
    FileTooLargeError,
    InvalidMimeTypeError,
    InvalidPDFError,
)

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 1024 * 64  # 64 KB
_MAGIC_READ_WINDOW = 1024


def sanitize_filename(filename: Optional[str]) -> str:
    """Sanitize an uploaded filename by stripping paths and unsafe characters."""
    if not filename:
        return "document.pdf"
    base_name = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base_name).strip("._")
    if not cleaned:
        return "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        return f"{cleaned}.pdf"
    return cleaned


def validate_upload_metadata(
    filename: Optional[str],
    content_type: Optional[str],
    settings: Settings,
) -> str:
    """Validate uploaded file extension and MIME type against configuration."""
    raw_name = (filename or "").strip()
    if raw_name and not raw_name.lower().endswith(".pdf"):
        raise InvalidMimeTypeError(
            message="Invalid file extension. Only '.pdf' files are accepted.",
            details={"filename": raw_name, "allowed_extensions": [".pdf"]},
        )

    normalized_mime = (content_type or "").split(";")[0].strip().lower()
    allowed_mimes = {m.lower() for m in settings.ALLOWED_MIME_TYPES}
    if normalized_mime not in allowed_mimes:
        raise InvalidMimeTypeError(
            message=(
                f"Unsupported media type '{normalized_mime or 'unknown'}'. "
                "Expected a PDF MIME type."
            ),
            details={
                "received_content_type": normalized_mime or None,
                "allowed_content_types": sorted(allowed_mimes),
            },
        )

    return sanitize_filename(raw_name)


def validate_pdf_magic_bytes(header_bytes: bytes, magic_bytes: bytes = b"%PDF-") -> None:
    """Verify the PDF magic header (%PDF-) exists within the opening byte window."""
    if magic_bytes not in header_bytes[:_MAGIC_READ_WINDOW]:
        raise InvalidPDFError(
            message="Invalid PDF file: missing '%PDF-' magic-byte signature."
        )


@asynccontextmanager
async def validated_temp_pdf(
    upload_file: UploadFile,
    settings: Settings,
) -> AsyncIterator[Tuple[Path, str]]:
    """
    Stream-validate an uploaded PDF into a temporary file and guarantee cleanup.

    Yields:
        Tuple of (temporary PDF file Path, sanitized filename).
    """
    safe_filename = validate_upload_metadata(
        filename=upload_file.filename,
        content_type=upload_file.content_type,
        settings=settings,
    )

    max_bytes = settings.max_upload_size_bytes
    total_bytes = 0
    header_buffer = bytearray()
    temp_path: Optional[Path] = None

    try:
        fd, raw_path = tempfile.mkstemp(prefix="pdf2html_", suffix=".pdf")
        temp_path = Path(raw_path)

        with os.fdopen(fd, "wb") as tmp_fp:
            while True:
                chunk = await upload_file.read(_CHUNK_SIZE)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise FileTooLargeError(max_size_mb=settings.MAX_UPLOAD_SIZE_MB)

                if len(header_buffer) < _MAGIC_READ_WINDOW:
                    needed = _MAGIC_READ_WINDOW - len(header_buffer)
                    header_buffer.extend(chunk[:needed])

                tmp_fp.write(chunk)

        if total_bytes == 0:
            raise EmptyFileError()

        validate_pdf_magic_bytes(bytes(header_buffer), settings.PDF_MAGIC_BYTES)
        logger.debug("Validated uploaded PDF '%s' (%d bytes) at %s", safe_filename, total_bytes, temp_path)

        yield temp_path, safe_filename

    finally:
        await upload_file.close()
        if temp_path is not None and temp_path.exists():
            try:
                temp_path.unlink()
                logger.debug("Cleaned up temporary file %s", temp_path)
            except OSError as exc:
                logger.warning("Failed to remove temporary file %s: %s", temp_path, exc)
