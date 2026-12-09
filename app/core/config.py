"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings configured via environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "Structured PDF to HTML Converter API"
    APP_VERSION: str = "1.0.0"
    APP_DESCRIPTION: str = (
        "Production-ready REST API that converts structured PDF documents into "
        "clean, semantic HTML while preserving headings, lists, tables, alignment, "
        "headers/footers, and page structure."
    )
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "production"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    MAX_UPLOAD_SIZE_MB: int = Field(default=20, ge=1, le=500)
    ALLOWED_MIME_TYPES: List[str] = Field(
        default_factory=lambda: ["application/pdf", "application/x-pdf"]
    )
    PDF_MAGIC_BYTES: bytes = b"%PDF-"

    HEADER_FOOTER_MARGIN_RATIO: float = Field(default=0.08, ge=0.0, le=0.25)
    MIN_TEXT_LENGTH_FOR_DIGITAL_PDF: int = Field(default=10, ge=1)
    HEADING_SIZE_RATIO_THRESHOLD: float = Field(default=1.15, ge=1.05, le=3.0)
    TABLE_OVERLAP_THRESHOLD: float = Field(default=0.45, ge=0.1, le=1.0)
    PRETTY_PRINT_HTML: bool = True
    INCLUDE_DEFAULT_STYLES: bool = True

    CORS_ORIGINS: List[str] = Field(default_factory=lambda: ["*"])

    @property
    def max_upload_size_bytes(self) -> int:
        """Return the maximum upload size in bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
