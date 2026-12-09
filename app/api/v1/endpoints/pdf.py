"""PDF to HTML conversion API endpoint."""

from typing import Optional

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.schemas.pdf import ErrorResponse, PDFConvertResponse
from app.services.converter import PDFToHTMLConverterService
from app.utils.validators import validated_temp_pdf

router = APIRouter(prefix="/pdf", tags=["PDF Conversion"])


def get_converter_service(
    settings: Settings = Depends(get_settings),
) -> PDFToHTMLConverterService:
    """Dependency factory for PDFToHTMLConverterService."""
    return PDFToHTMLConverterService(settings=settings)


@router.post(
    "/convert",
    response_model=PDFConvertResponse,
    summary="Convert Structured PDF to Semantic HTML",
    description=(
        "Upload a digital/structured PDF document via multipart/form-data and receive "
        "clean, semantic HTML preserving headings, paragraphs, lists, tables, text "
        "alignment, headers/footers, and page breaks."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Empty, invalid, or corrupted PDF."},
        413: {"model": ErrorResponse, "description": "Uploaded file exceeds size limit."},
        415: {"model": ErrorResponse, "description": "Unsupported file MIME type."},
        422: {
            "model": ErrorResponse,
            "description": "Scanned/image-only PDF detected; OCR is required.",
        },
    },
)
async def convert_pdf_to_html(
    file: UploadFile = File(..., description="PDF document to convert."),
    include_styles: Optional[bool] = Query(
        default=None,
        description="Whether to embed default clean CSS styles in the generated HTML.",
    ),
    settings: Settings = Depends(get_settings),
    converter: PDFToHTMLConverterService = Depends(get_converter_service),
) -> PDFConvertResponse:
    """Validate uploaded PDF, extract structured layout, and return semantic HTML."""
    async with validated_temp_pdf(upload_file=file, settings=settings) as (
        temp_path,
        safe_filename,
    ):
        return await run_in_threadpool(
            converter.convert,
            pdf_path=temp_path,
            original_filename=safe_filename,
            include_styles=include_styles,
        )
