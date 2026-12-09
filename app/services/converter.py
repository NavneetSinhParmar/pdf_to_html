"""Orchestrator service coordinating PDF extraction, structure detection, and HTML generation."""

import logging
from pathlib import Path
import time
from typing import Optional

from app.core.config import Settings
from app.schemas.pdf import ConversionMetadata, PDFConvertResponse
from app.services.html_generator import HTMLGenerator
from app.services.pdf_extractor import BaseOCRProcessor, PDFExtractor
from app.services.structure_detector import StructureDetector

logger = logging.getLogger(__name__)


class PDFToHTMLConverterService:
    """High-level application service executing the end-to-end PDF-to-HTML pipeline."""

    def __init__(
        self,
        settings: Settings,
        ocr_processor: Optional[BaseOCRProcessor] = None,
    ) -> None:
        self._settings = settings
        self._extractor = PDFExtractor(settings=settings, ocr_processor=ocr_processor)
        self._detector = StructureDetector(settings=settings)
        self._generator = HTMLGenerator(settings=settings)

    def convert(
        self,
        pdf_path: Path,
        original_filename: str,
        include_styles: Optional[bool] = None,
    ) -> PDFConvertResponse:
        """Convert a validated PDF file on disk into a PDFConvertResponse."""
        start_time = time.perf_counter()

        extracted = self._extractor.extract(pdf_path)
        structured = self._detector.detect(extracted)

        use_styles = (
            self._settings.INCLUDE_DEFAULT_STYLES
            if include_styles is None
            else include_styles
        )
        rendered_html = self._generator.generate(
            document=structured,
            fallback_title=original_filename,
            include_styles=use_styles,
        )

        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        logger.info(
            "Converted '%s' (%d pages, headings=%d, paragraphs=%d, lists=%d, tables=%d) in %.2f ms",
            original_filename,
            structured.total_pages,
            structured.stats.headings_count,
            structured.stats.paragraphs_count,
            structured.stats.lists_count,
            structured.stats.tables_count,
            elapsed_ms,
        )

        metadata = ConversionMetadata(
            title=structured.title,
            author=structured.author,
            subject=structured.subject,
            headings_count=structured.stats.headings_count,
            paragraphs_count=structured.stats.paragraphs_count,
            lists_count=structured.stats.lists_count,
            tables_count=structured.stats.tables_count,
            headers_count=structured.stats.headers_count,
            footers_count=structured.stats.footers_count,
            processing_time_ms=elapsed_ms,
        )

        return PDFConvertResponse(
            success=True,
            filename=original_filename,
            content_type="text/html",
            total_pages=structured.total_pages,
            html=rendered_html,
            metadata=metadata,
        )
