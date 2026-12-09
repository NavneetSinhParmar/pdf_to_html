"""Low-level PDF layout, text, and table extraction using PyMuPDF (fitz)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF

from app.core.config import Settings
from app.core.exceptions import CorruptedPDFError, ScannedPDFError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BBox:
    """Axis-aligned bounding box in PDF page coordinates (points)."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2.0

    def intersection_area(self, other: "BBox") -> float:
        ix0 = max(self.x0, other.x0)
        iy0 = max(self.y0, other.y0)
        ix1 = min(self.x1, other.x1)
        iy1 = min(self.y1, other.y1)
        if ix1 <= ix0 or iy1 <= iy0:
            return 0.0
        return (ix1 - ix0) * (iy1 - iy0)

    def contains_point(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


@dataclass
class ExtractedSpan:
    """A contiguous run of text sharing font, size, style, and color."""

    text: str
    font_name: str
    font_size: float
    flags: int
    is_bold: bool
    is_italic: bool
    is_monospace: bool
    color_hex: str
    bbox: BBox


@dataclass
class ExtractedLine:
    """A single visual line of text composed of one or more spans."""

    spans: List[ExtractedSpan]
    bbox: BBox
    block_no: int

    @property
    def text(self) -> str:
        return "".join(span.text for span in self.spans)

    @property
    def dominant_font_size(self) -> float:
        total_chars = 0
        weighted_sum = 0.0
        for span in self.spans:
            stripped = span.text.strip()
            if stripped:
                weight = len(stripped)
                weighted_sum += span.font_size * weight
                total_chars += weight
        if total_chars == 0:
            return self.spans[0].font_size if self.spans else 12.0
        return weighted_sum / total_chars

    @property
    def is_mostly_bold(self) -> bool:
        non_ws = [span for span in self.spans if span.text.strip()]
        if not non_ws:
            return False
        bold_chars = sum(len(s.text.strip()) for s in non_ws if s.is_bold)
        total_chars = sum(len(s.text.strip()) for s in non_ws)
        return total_chars > 0 and (bold_chars / total_chars) >= 0.85


@dataclass
class ExtractedTable:
    """A detected table with normalized cell rows and bounding box."""

    rows: List[List[str]]
    bbox: BBox
    has_header: bool = True

    @property
    def col_count(self) -> int:
        return max((len(row) for row in self.rows), default=0)


@dataclass
class ExtractedPage:
    """Raw extracted layout elements for a single PDF page."""

    page_number: int
    width: float
    height: float
    lines: List[ExtractedLine] = field(default_factory=list)
    tables: List[ExtractedTable] = field(default_factory=list)
    image_count: int = 0
    total_chars: int = 0


@dataclass
class ExtractedDocument:
    """Complete raw extraction result for a multi-page PDF document."""

    pages: List[ExtractedPage]
    total_pages: int
    metadata: Dict[str, Optional[str]]
    total_chars: int
    total_images: int


class BaseOCRProcessor(ABC):
    """
    Extension point for OCR integration on scanned or image-only PDFs.

    Implementations (e.g., Tesseract, PaddleOCR, cloud vision APIs) can inherit
    from this class and be injected into `PDFExtractor` without altering the
    rest of the conversion pipeline.
    """

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this OCR backend is configured and ready to run."""

    @abstractmethod
    def extract_page_from_image(
        self,
        image_bytes: bytes,
        page_number: int,
        width: float,
        height: float,
    ) -> ExtractedPage:
        """Convert a rendered page image into an ExtractedPage."""


class NoOpOCRProcessor(BaseOCRProcessor):
    """Default placeholder OCR processor when OCR is not configured."""

    def is_available(self) -> bool:
        return False

    def extract_page_from_image(
        self,
        image_bytes: bytes,
        page_number: int,
        width: float,
        height: float,
    ) -> ExtractedPage:
        raise NotImplementedError("OCR processor is not configured.")


class PDFExtractor:
    """Extracts text blocks, spans, font metadata, coordinates, and tables via PyMuPDF."""

    def __init__(
        self,
        settings: Settings,
        ocr_processor: Optional[BaseOCRProcessor] = None,
    ) -> None:
        self._settings = settings
        self._ocr_processor = ocr_processor or NoOpOCRProcessor()

    def extract(self, pdf_path: Path) -> ExtractedDocument:
        """Parse the PDF at `pdf_path` and return structured raw page elements."""
        try:
            doc = fitz.open(str(pdf_path))
        except (fitz.FileDataError, RuntimeError, ValueError) as exc:
            logger.warning("Failed to open PDF '%s': %s", pdf_path.name, exc)
            raise CorruptedPDFError(
                "Unable to parse the uploaded PDF. The file may be corrupted or invalid."
            ) from exc

        try:
            if doc.is_encrypted and doc.needs_pass:
                raise CorruptedPDFError(
                    "Encrypted or password-protected PDFs are not supported."
                )

            if doc.page_count == 0:
                raise CorruptedPDFError("The PDF document contains zero pages.")

            raw_meta = doc.metadata or {}
            metadata: Dict[str, Optional[str]] = {
                "title": self._clean_meta(raw_meta.get("title")),
                "author": self._clean_meta(raw_meta.get("author")),
                "subject": self._clean_meta(raw_meta.get("subject")),
            }

            pages: List[ExtractedPage] = []
            total_chars = 0
            total_images = 0

            for idx in range(doc.page_count):
                page = doc.load_page(idx)
                extracted_page = self._extract_page(page, page_number=idx + 1)
                pages.append(extracted_page)
                total_chars += extracted_page.total_chars
                total_images += extracted_page.image_count

            if total_chars < self._settings.MIN_TEXT_LENGTH_FOR_DIGITAL_PDF:
                if self._ocr_processor.is_available():
                    pages = self._run_ocr_fallback(doc, pages)
                    total_chars = sum(p.total_chars for p in pages)
                else:
                    logger.info(
                        "Detected scanned/textless PDF (pages=%d, chars=%d, images=%d)",
                        doc.page_count,
                        total_chars,
                        total_images,
                    )
                    raise ScannedPDFError(
                        details={
                            "ocr_required": True,
                            "total_pages": doc.page_count,
                            "detected_images": total_images,
                            "extracted_characters": total_chars,
                        }
                    )

            return ExtractedDocument(
                pages=pages,
                total_pages=doc.page_count,
                metadata=metadata,
                total_chars=total_chars,
                total_images=total_images,
            )
        finally:
            doc.close()

    def _run_ocr_fallback(
        self, doc: fitz.Document, existing_pages: List[ExtractedPage]
    ) -> List[ExtractedPage]:
        """Run the configured OCR processor page-by-page when digital text is absent."""
        ocr_pages: List[ExtractedPage] = []
        for idx, page_info in enumerate(existing_pages):
            page = doc.load_page(idx)
            pix = page.get_pixmap(dpi=200)
            ocr_page = self._ocr_processor.extract_page_from_image(
                image_bytes=pix.tobytes("png"),
                page_number=page_info.page_number,
                width=page_info.width,
                height=page_info.height,
            )
            ocr_pages.append(ocr_page)
        return ocr_pages

    def _extract_page(self, page: fitz.Page, page_number: int) -> ExtractedPage:
        """Extract tables, text lines, and images from a single PyMuPDF page."""
        rect = page.rect
        tables = self._extract_tables(page)
        table_bboxes = [t.bbox for t in tables]

        text_dict = page.get_text("dict", sort=True)
        lines: List[ExtractedLine] = []
        total_chars = 0

        for block_idx, block in enumerate(text_dict.get("blocks", [])):
            if block.get("type", 0) != 0:
                continue

            block_no = int(block.get("number", block_idx))
            for raw_line in block.get("lines", []):
                line_bbox = self._to_bbox(raw_line.get("bbox", (0, 0, 0, 0)))
                spans = self._extract_spans(raw_line.get("spans", []))
                if not spans:
                    continue

                line_text = "".join(s.text for s in spans).strip()
                if not line_text:
                    continue

                total_chars += len(line_text)

                if self._overlaps_any_table(line_bbox, table_bboxes):
                    continue

                lines.append(
                    ExtractedLine(
                        spans=spans,
                        bbox=line_bbox,
                        block_no=block_no,
                    )
                )

        # Include table cell text in total character count for scanned PDF detection
        for table in tables:
            for row in table.rows:
                total_chars += sum(len(cell.strip()) for cell in row)

        image_count = len(page.get_images(full=False))

        return ExtractedPage(
            page_number=page_number,
            width=float(rect.width),
            height=float(rect.height),
            lines=lines,
            tables=tables,
            image_count=image_count,
            total_chars=total_chars,
        )

    def _extract_tables(self, page: fitz.Page) -> List[ExtractedTable]:
        """Detect tables on a page using PyMuPDF's built-in table finder."""
        if not hasattr(page, "find_tables"):
            return []

        detected: List[ExtractedTable] = []
        try:
            finder = page.find_tables()
        except Exception as exc:
            logger.debug("Table detection skipped on page due to error: %s", exc)
            return []

        for table in getattr(finder, "tables", []):
            raw_rows = table.extract() or []
            cleaned_rows = self._normalize_table_rows(raw_rows)
            if not cleaned_rows:
                continue

            has_content = any(cell for row in cleaned_rows for cell in row)
            if not has_content:
                continue

            bbox = self._to_bbox(table.bbox)
            has_header = len(cleaned_rows) >= 2 and all(
                bool(cell) for cell in cleaned_rows[0]
            )
            detected.append(
                ExtractedTable(
                    rows=cleaned_rows,
                    bbox=bbox,
                    has_header=has_header,
                )
            )

        detected.sort(key=lambda t: (t.bbox.y0, t.bbox.x0))
        return detected

    @staticmethod
    def _normalize_table_rows(raw_rows: List[List[Optional[str]]]) -> List[List[str]]:
        """Clean extracted table cell text and drop completely empty rows."""
        normalized: List[List[str]] = []
        for row in raw_rows:
            cleaned_row = [
                " ".join((cell or "").split()) for cell in row
            ]
            if any(cleaned_row):
                normalized.append(cleaned_row)
        return normalized

    def _extract_spans(self, raw_spans: List[Dict[str, Any]]) -> List[ExtractedSpan]:
        """Convert raw PyMuPDF span dicts into typed ExtractedSpan instances."""
        spans: List[ExtractedSpan] = []
        for raw_span in raw_spans:
            text = raw_span.get("text", "")
            if not text:
                continue

            font_name = str(raw_span.get("font", ""))
            font_lower = font_name.lower()
            flags = int(raw_span.get("flags", 0))
            font_size = float(raw_span.get("size", 12.0))

            is_bold = bool(flags & (1 << 4)) or any(
                token in font_lower
                for token in ("bold", "black", "heavy", "demi", "semibold")
            )
            is_italic = bool(flags & (1 << 1)) or any(
                token in font_lower for token in ("italic", "oblique", "slant")
            )
            is_monospace = bool(flags & (1 << 3)) or any(
                token in font_lower for token in ("mono", "courier", "consolas", "menlo")
            )

            color_int = int(raw_span.get("color", 0))
            color_hex = f"#{color_int & 0xFFFFFF:06x}"

            spans.append(
                ExtractedSpan(
                    text=text,
                    font_name=font_name,
                    font_size=font_size,
                    flags=flags,
                    is_bold=is_bold,
                    is_italic=is_italic,
                    is_monospace=is_monospace,
                    color_hex=color_hex,
                    bbox=self._to_bbox(raw_span.get("bbox", (0, 0, 0, 0))),
                )
            )
        return spans

    def _overlaps_any_table(
        self, line_bbox: BBox, table_bboxes: List[BBox]
    ) -> bool:
        """Check whether a text line lies inside or substantially overlaps a table."""
        if not table_bboxes:
            return False

        line_area = line_bbox.area
        for table_bbox in table_bboxes:
            if table_bbox.contains_point(line_bbox.center_x, line_bbox.center_y):
                return True
            if line_area > 0:
                overlap_ratio = line_bbox.intersection_area(table_bbox) / line_area
                if overlap_ratio >= self._settings.TABLE_OVERLAP_THRESHOLD:
                    return True
        return False

    @staticmethod
    def _to_bbox(coords: Tuple[float, float, float, float]) -> BBox:
        return BBox(
            x0=float(coords[0]),
            y0=float(coords[1]),
            x1=float(coords[2]),
            y1=float(coords[3]),
        )

    @staticmethod
    def _clean_meta(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None
