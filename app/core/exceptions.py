"""Custom exception hierarchy for the PDF to HTML Converter API."""

from typing import Any, Dict, Optional


class PDFConverterException(Exception):
    """Base exception for all PDF conversion and validation errors."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_code: str = "pdf_conversion_error",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}


class EmptyFileError(PDFConverterException):
    """Raised when an uploaded file has zero bytes."""

    def __init__(self, message: str = "Uploaded PDF file is empty.") -> None:
        super().__init__(
            message=message,
            status_code=400,
            error_code="empty_file",
        )


class InvalidMimeTypeError(PDFConverterException):
    """Raised when the uploaded file's MIME type or extension is not a PDF."""

    def __init__(
        self,
        message: str = "Unsupported file type. Only PDF files are accepted.",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=415,
            error_code="invalid_mime_type",
            details=details,
        )


class InvalidPDFError(PDFConverterException):
    """Raised when a file fails PDF signature/magic-byte validation."""

    def __init__(
        self,
        message: str = "Invalid PDF file. File signature does not match %PDF-.",
    ) -> None:
        super().__init__(
            message=message,
            status_code=400,
            error_code="invalid_pdf",
        )


class FileTooLargeError(PDFConverterException):
    """Raised when the uploaded file exceeds the configured size limit."""

    def __init__(self, max_size_mb: int) -> None:
        super().__init__(
            message=f"Uploaded file exceeds maximum allowed size of {max_size_mb} MB.",
            status_code=413,
            error_code="file_too_large",
            details={"max_upload_size_mb": max_size_mb},
        )


class CorruptedPDFError(PDFConverterException):
    """Raised when a PDF cannot be parsed, is damaged, or is encrypted."""

    def __init__(
        self,
        message: str = "The uploaded PDF appears to be corrupted or unreadable.",
    ) -> None:
        super().__init__(
            message=message,
            status_code=400,
            error_code="corrupted_pdf",
        )


class ScannedPDFError(PDFConverterException):
    """Raised when a PDF contains no extractable text layer and requires OCR."""

    def __init__(
        self,
        message: str = (
            "This PDF appears to be scanned or image-based with no extractable text layer. "
            "OCR (Optical Character Recognition) is required to convert this document."
        ),
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        merged_details = {"ocr_required": True}
        if details:
            merged_details.update(details)
        super().__init__(
            message=message,
            status_code=422,
            error_code="ocr_required",
            details=merged_details,
        )
