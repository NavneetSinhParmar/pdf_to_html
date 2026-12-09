"""Pydantic models for PDF conversion, health check, and error responses."""

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class ConversionMetadata(BaseModel):
    """Metadata describing the converted PDF document and structural counts."""

    title: Optional[str] = Field(default=None, description="PDF document title if present.")
    author: Optional[str] = Field(default=None, description="PDF document author if present.")
    subject: Optional[str] = Field(default=None, description="PDF document subject if present.")
    headings_count: int = Field(default=0, ge=0, description="Total headings detected.")
    paragraphs_count: int = Field(default=0, ge=0, description="Total paragraphs detected.")
    lists_count: int = Field(default=0, ge=0, description="Total ordered/unordered lists detected.")
    tables_count: int = Field(default=0, ge=0, description="Total tables detected.")
    headers_count: int = Field(default=0, ge=0, description="Total page headers detected.")
    footers_count: int = Field(default=0, ge=0, description="Total page footers detected.")
    processing_time_ms: float = Field(default=0.0, ge=0.0, description="Conversion duration in ms.")


class PDFConvertResponse(BaseModel):
    """Response payload returned after converting a PDF document to HTML."""

    success: bool = Field(default=True, description="Indicates conversion succeeded.")
    filename: str = Field(..., description="Sanitized original filename of the uploaded PDF.")
    content_type: str = Field(default="text/html", description="Generated output content type.")
    total_pages: int = Field(..., ge=1, description="Total number of pages processed.")
    html: str = Field(..., description="Generated clean, semantic HTML document.")
    metadata: ConversionMetadata = Field(
        default_factory=ConversionMetadata,
        description="Document metadata and structural extraction statistics.",
    )


class HealthResponse(BaseModel):
    """Response payload for API health checks."""

    status: str = Field(default="healthy", description="Service health state.")
    app_name: str = Field(..., description="Application name.")
    version: str = Field(..., description="Application version.")
    environment: str = Field(..., description="Runtime environment name.")
    timestamp: datetime = Field(..., description="UTC timestamp of the health check.")


class AppInfoResponse(BaseModel):
    """Basic application metadata returned by the API v1 root endpoint."""

    app_name: str
    version: str
    description: str
    docs_url: str
    health_url: str
    convert_url: str


class ErrorResponse(BaseModel):
    """Standardized error payload returned for handled API errors."""

    success: bool = False
    error_code: str
    detail: str
    details: Dict[str, Any] = Field(default_factory=dict)
