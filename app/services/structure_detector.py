"""Semantic structure detection from extracted PDF layout elements."""

from collections import Counter
from dataclasses import dataclass, field
import logging
import re
from typing import Dict, List, Literal, Optional, Set, Tuple, Union

from app.core.config import Settings
from app.services.pdf_extractor import (
    BBox,
    ExtractedDocument,
    ExtractedLine,
    ExtractedPage,
    ExtractedSpan,
    ExtractedTable,
)

logger = logging.getLogger(__name__)

Alignment = Literal["left", "center", "right", "justify"]

_UNORDERED_LIST_RE = re.compile(r"^\s*([•●○▪▫‣–—\-\*])\s+(.+)$")
_ORDERED_LIST_RE = re.compile(
    r"^\s*((?:\d{1,3}|[a-z]|[ivxlcdm]{1,5})[.)]|\(\d{1,3}\))\s+(.+)$",
    re.IGNORECASE,
)
_PAGE_NUMBER_RE = re.compile(
    r"^\s*(?:page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?\s*$|^\s*-\s*\d+\s*-\s*$",
    re.IGNORECASE,
)


@dataclass
class InlineSpan:
    """Normalized inline text run with semantic styling flags."""

    text: str
    is_bold: bool = False
    is_italic: bool = False
    is_monospace: bool = False
    color_hex: str = "#000000"


@dataclass
class HeadingElement:
    """Semantic heading node (h1-h6)."""

    level: int
    spans: List[InlineSpan]
    alignment: Alignment
    bbox: BBox


@dataclass
class ParagraphElement:
    """Semantic paragraph node (<p>)."""

    spans: List[InlineSpan]
    alignment: Alignment
    bbox: BBox


@dataclass
class ListItem:
    """Single item inside an ordered or unordered list."""

    spans: List[InlineSpan]
    marker: str
    bbox: BBox


@dataclass
class ListElement:
    """Semantic list node (<ul> or <ol>)."""

    ordered: bool
    items: List[ListItem]
    alignment: Alignment
    bbox: BBox


@dataclass
class TableElement:
    """Semantic table node (<table>)."""

    rows: List[List[str]]
    has_header: bool
    bbox: BBox


@dataclass
class HeaderFooterElement:
    """Detected page header or footer."""

    kind: Literal["header", "footer"]
    text: str
    alignment: Alignment


DocumentElement = Union[HeadingElement, ParagraphElement, ListElement, TableElement]


@dataclass
class PageStructure:
    """Structured semantic representation of a single page."""

    page_number: int
    width: float
    height: float
    header: Optional[HeaderFooterElement] = None
    elements: List[DocumentElement] = field(default_factory=list)
    footer: Optional[HeaderFooterElement] = None


@dataclass
class DocumentStats:
    """Summary counts of detected semantic elements."""

    headings_count: int = 0
    paragraphs_count: int = 0
    lists_count: int = 0
    tables_count: int = 0
    headers_count: int = 0
    footers_count: int = 0


@dataclass
class StructuredDocument:
    """Complete structured representation ready for HTML generation."""

    pages: List[PageStructure]
    total_pages: int
    title: Optional[str]
    author: Optional[str]
    subject: Optional[str]
    body_font_size: float
    stats: DocumentStats


class StructureDetector:
    """Analyzes font sizes, weights, coordinates, and repetition to infer semantics."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def detect(self, extracted: ExtractedDocument) -> StructuredDocument:
        """Convert raw extracted PDF pages into a semantic StructuredDocument."""
        body_font_size = self._compute_body_font_size(extracted)
        header_patterns, footer_patterns = self._detect_repeating_margin_patterns(
            extracted
        )
        heading_size_map = self._build_heading_level_map(
            extracted, body_font_size, header_patterns, footer_patterns
        )

        stats = DocumentStats()
        structured_pages: List[PageStructure] = []

        for page in extracted.pages:
            page_struct = self._process_page(
                page=page,
                body_font_size=body_font_size,
                heading_size_map=heading_size_map,
                header_patterns=header_patterns,
                footer_patterns=footer_patterns,
                stats=stats,
            )
            structured_pages.append(page_struct)

        logger.debug(
            "Detected structure: body_font=%.1fpt, headings=%d, paragraphs=%d, lists=%d, tables=%d",
            body_font_size,
            stats.headings_count,
            stats.paragraphs_count,
            stats.lists_count,
            stats.tables_count,
        )

        return StructuredDocument(
            pages=structured_pages,
            total_pages=extracted.total_pages,
            title=extracted.metadata.get("title"),
            author=extracted.metadata.get("author"),
            subject=extracted.metadata.get("subject"),
            body_font_size=body_font_size,
            stats=stats,
        )

    def _compute_body_font_size(self, extracted: ExtractedDocument) -> float:
        """Find the dominant (most character-frequent) font size across the document."""
        size_weights: Counter[float] = Counter()
        for page in extracted.pages:
            for line in page.lines:
                for span in line.spans:
                    cleaned = span.text.strip()
                    if cleaned:
                        rounded = round(span.font_size, 1)
                        size_weights[rounded] += len(cleaned)

        if not size_weights:
            return 12.0
        return float(size_weights.most_common(1)[0][0])

    def _detect_repeating_margin_patterns(
        self, extracted: ExtractedDocument
    ) -> Tuple[Set[str], Set[str]]:
        """Identify text repeating in top/bottom margins across multiple pages."""
        margin_ratio = self._settings.HEADER_FOOTER_MARGIN_RATIO
        top_counts: Counter[str] = Counter()
        bottom_counts: Counter[str] = Counter()

        for page in extracted.pages:
            top_limit = page.height * margin_ratio
            bottom_limit = page.height * (1.0 - margin_ratio)

            page_top_seen: Set[str] = set()
            page_bottom_seen: Set[str] = set()

            for line in page.lines:
                normalized = self._normalize_margin_text(line.text)
                if not normalized:
                    continue
                if line.bbox.y0 <= top_limit:
                    page_top_seen.add(normalized)
                elif line.bbox.y1 >= bottom_limit:
                    page_bottom_seen.add(normalized)

            for norm in page_top_seen:
                top_counts[norm] += 1
            for norm in page_bottom_seen:
                bottom_counts[norm] += 1

        if extracted.total_pages < 2:
            return set(), set()

        min_occurrences = max(2, (extracted.total_pages + 1) // 2)
        headers = {k for k, count in top_counts.items() if count >= min_occurrences}
        footers = {k for k, count in bottom_counts.items() if count >= min_occurrences}
        return headers, footers

    def _build_heading_level_map(
        self,
        extracted: ExtractedDocument,
        body_font_size: float,
        header_patterns: Set[str],
        footer_patterns: Set[str],
    ) -> Dict[float, int]:
        """Rank heading font sizes descending and map them to HTML h1..h6 levels."""
        min_heading_size = body_font_size * self._settings.HEADING_SIZE_RATIO_THRESHOLD
        heading_sizes: Set[float] = set()

        for page in extracted.pages:
            for line in page.lines:
                if self._is_header_or_footer_line(
                    line, page, header_patterns, footer_patterns
                ):
                    continue
                if self._matches_list_marker(line.text) is not None:
                    continue

                dom_size = round(line.dominant_font_size * 2) / 2.0
                if dom_size >= min_heading_size:
                    heading_sizes.add(dom_size)

        sorted_sizes = sorted(heading_sizes, reverse=True)
        return {size: min(idx + 1, 6) for idx, size in enumerate(sorted_sizes)}

    def _process_page(
        self,
        page: ExtractedPage,
        body_font_size: float,
        heading_size_map: Dict[float, int],
        header_patterns: Set[str],
        footer_patterns: Set[str],
        stats: DocumentStats,
    ) -> PageStructure:
        """Classify and group all elements on a single page in reading order."""
        header_lines: List[ExtractedLine] = []
        footer_lines: List[ExtractedLine] = []
        body_lines: List[ExtractedLine] = []

        margin_ratio = self._settings.HEADER_FOOTER_MARGIN_RATIO
        top_limit = page.height * margin_ratio
        bottom_limit = page.height * (1.0 - margin_ratio)

        for line in page.lines:
            kind = self._classify_margin_line(
                line, page, top_limit, bottom_limit, header_patterns, footer_patterns
            )
            if kind == "header":
                header_lines.append(line)
            elif kind == "footer":
                footer_lines.append(line)
            else:
                body_lines.append(line)

        content_left, content_right = self._estimate_content_bounds(body_lines, page)

        page_header = self._build_header_footer(
            "header", header_lines, content_left, content_right, page.width
        )
        page_footer = self._build_header_footer(
            "footer", footer_lines, content_left, content_right, page.width
        )
        if page_header:
            stats.headers_count += 1
        if page_footer:
            stats.footers_count += 1

        # Combine body lines and tables into vertical reading order
        stream: List[Tuple[float, float, Literal["line", "table"], object]] = []
        for line in body_lines:
            stream.append((line.bbox.y0, line.bbox.x0, "line", line))
        for table in page.tables:
            stream.append((table.bbox.y0, table.bbox.x0, "table", table))
        stream.sort(key=lambda item: (round(item[0], 1), item[1]))

        elements = self._build_elements_from_stream(
            stream=stream,
            body_font_size=body_font_size,
            heading_size_map=heading_size_map,
            content_left=content_left,
            content_right=content_right,
            page_width=page.width,
            stats=stats,
        )

        return PageStructure(
            page_number=page.page_number,
            width=page.width,
            height=page.height,
            header=page_header,
            elements=elements,
            footer=page_footer,
        )

    def _build_elements_from_stream(
        self,
        stream: List[Tuple[float, float, Literal["line", "table"], object]],
        body_font_size: float,
        heading_size_map: Dict[float, int],
        content_left: float,
        content_right: float,
        page_width: float,
        stats: DocumentStats,
    ) -> List[DocumentElement]:
        """Group sorted lines and tables into headings, lists, paragraphs, and tables."""
        elements: List[DocumentElement] = []
        pending_para_lines: List[Tuple[ExtractedLine, Alignment]] = []
        pending_heading: Optional[Tuple[int, List[ExtractedLine], Alignment]] = None
        pending_list: Optional[ListElement] = None

        def flush_paragraph() -> None:
            nonlocal pending_para_lines
            if not pending_para_lines:
                return
            para = self._finalize_paragraph(
                pending_para_lines, content_left, content_right
            )
            elements.append(para)
            stats.paragraphs_count += 1
            pending_para_lines = []

        def flush_heading() -> None:
            nonlocal pending_heading
            if pending_heading is None:
                return
            level, lines, align = pending_heading
            heading = self._finalize_heading(level, lines, align)
            elements.append(heading)
            stats.headings_count += 1
            pending_heading = None

        def flush_list() -> None:
            nonlocal pending_list
            if pending_list is None:
                return
            elements.append(pending_list)
            stats.lists_count += 1
            pending_list = None

        def flush_all() -> None:
            flush_heading()
            flush_list()
            flush_paragraph()

        max_size_heading_level = max(heading_size_map.values(), default=1)

        for _, _, item_type, payload in stream:
            if item_type == "table":
                flush_all()
                table: ExtractedTable = payload  # type: ignore[assignment]
                elements.append(
                    TableElement(
                        rows=table.rows,
                        has_header=table.has_header,
                        bbox=table.bbox,
                    )
                )
                stats.tables_count += 1
                continue

            line: ExtractedLine = payload  # type: ignore[assignment]
            line_align = self._detect_alignment(
                line.bbox, content_left, content_right, page_width
            )

            # 1. Check list item
            list_match = self._matches_list_marker(line.text)
            if list_match is not None:
                flush_heading()
                flush_paragraph()
                ordered, marker, content_start_idx = list_match
                item_spans = self._strip_prefix_from_spans(line.spans, content_start_idx)
                list_item = ListItem(spans=item_spans, marker=marker, bbox=line.bbox)

                if pending_list is not None and pending_list.ordered == ordered:
                    pending_list.items.append(list_item)
                    pending_list.bbox = self._merge_bboxes(pending_list.bbox, line.bbox)
                else:
                    flush_list()
                    pending_list = ListElement(
                        ordered=ordered,
                        items=[list_item],
                        alignment="left",
                        bbox=line.bbox,
                    )
                continue

            # 2. Check heading
            heading_level = self._classify_heading_level(
                line=line,
                body_font_size=body_font_size,
                heading_size_map=heading_size_map,
                max_size_heading_level=max_size_heading_level,
            )
            if heading_level is not None:
                flush_list()
                flush_paragraph()
                if pending_heading is not None:
                    prev_level, prev_lines, prev_align = pending_heading
                    last_line = prev_lines[-1]
                    gap = line.bbox.y0 - last_line.bbox.y1
                    line_height = max(last_line.bbox.height, line.bbox.height, 10.0)
                    if (
                        prev_level == heading_level
                        and prev_align == line_align
                        and gap <= line_height * 0.7
                    ):
                        prev_lines.append(line)
                        continue
                    flush_heading()

                pending_heading = (heading_level, [line], line_align)
                continue

            # 3. Check list continuation line (indented wrapped text after a list item)
            if pending_list is not None and pending_list.items:
                last_item = pending_list.items[-1]
                gap = line.bbox.y0 - last_item.bbox.y1
                line_height = max(last_item.bbox.height, line.bbox.height, 10.0)
                if (
                    gap <= line_height * 0.65
                    and line.bbox.x0 >= last_item.bbox.x0 + 4.0
                ):
                    cont_spans = self._convert_spans(line.spans)
                    last_item.spans = self._join_span_lists(last_item.spans, cont_spans)
                    last_item.bbox = self._merge_bboxes(last_item.bbox, line.bbox)
                    pending_list.bbox = self._merge_bboxes(pending_list.bbox, line.bbox)
                    continue
                flush_list()

            # 4. Regular paragraph line
            flush_heading()
            if pending_para_lines:
                prev_line, prev_align = pending_para_lines[-1]
                if not self._should_merge_paragraph_lines(
                    prev_line=prev_line,
                    prev_align=prev_align,
                    curr_line=line,
                    curr_align=line_align,
                ):
                    flush_paragraph()

            pending_para_lines.append((line, line_align))

        flush_all()
        return elements

    def _classify_heading_level(
        self,
        line: ExtractedLine,
        body_font_size: float,
        heading_size_map: Dict[float, int],
        max_size_heading_level: int,
    ) -> Optional[int]:
        """Determine heading level (1-6) from size tier or bold standalone styling."""
        rounded_size = round(line.dominant_font_size * 2) / 2.0
        if rounded_size in heading_size_map:
            return heading_size_map[rounded_size]

        text = line.text.strip()
        if (
            line.is_mostly_bold
            and line.dominant_font_size >= body_font_size * 0.98
            and 2 <= len(text) <= 95
            and not text.endswith((".", ",", ";"))
        ):
            return min(max_size_heading_level + 1, 6)

        return None

    def _should_merge_paragraph_lines(
        self,
        prev_line: ExtractedLine,
        prev_align: Alignment,
        curr_line: ExtractedLine,
        curr_align: Alignment,
    ) -> bool:
        """Decide whether two consecutive lines belong to the same paragraph."""
        if prev_align != curr_align and not (
            prev_align == "left" and curr_align == "left"
        ):
            # Allow centered multi-line or right-aligned multi-line only when alignments match
            return False

        line_height = max(prev_line.bbox.height, curr_line.bbox.height, 10.0)
        vertical_gap = curr_line.bbox.y0 - prev_line.bbox.y1
        if vertical_gap > line_height * 0.65 or vertical_gap < -line_height * 0.5:
            return False

        # Significant font size shift starts a new paragraph
        if abs(prev_line.dominant_font_size - curr_line.dominant_font_size) > 1.5:
            return False

        # Different block with noticeable horizontal indent shift usually indicates a new paragraph
        if (
            prev_line.block_no != curr_line.block_no
            and abs(curr_line.bbox.x0 - prev_line.bbox.x0) > 12.0
        ):
            return False

        return True

    def _finalize_paragraph(
        self,
        lines_with_align: List[Tuple[ExtractedLine, Alignment]],
        content_left: float,
        content_right: float,
    ) -> ParagraphElement:
        """Merge paragraph lines into a single ParagraphElement and infer justification."""
        merged_spans: List[InlineSpan] = []
        bbox = lines_with_align[0][0].bbox

        for idx, (line, _) in enumerate(lines_with_align):
            bbox = self._merge_bboxes(bbox, line.bbox)
            line_spans = self._convert_spans(line.spans)
            if idx == 0:
                merged_spans = line_spans
            else:
                merged_spans = self._join_span_lists(merged_spans, line_spans)

        # Detect justified text when non-final lines stretch across both margins
        alignments = [align for _, align in lines_with_align]
        dominant_align: Alignment = Counter(alignments).most_common(1)[0][0]
        if len(lines_with_align) >= 2 and dominant_align == "left":
            body_lines = [line for line, _ in lines_with_align[:-1]]
            content_width = content_right - content_left
            if content_width > 50 and all(
                abs(ln.bbox.x0 - content_left) <= 12.0
                and abs(content_right - ln.bbox.x1) <= 15.0
                for ln in body_lines
            ):
                dominant_align = "justify"

        return ParagraphElement(
            spans=self._merge_adjacent_spans(merged_spans),
            alignment=dominant_align,
            bbox=bbox,
        )

    def _finalize_heading(
        self, level: int, lines: List[ExtractedLine], alignment: Alignment
    ) -> HeadingElement:
        merged_spans: List[InlineSpan] = []
        bbox = lines[0].bbox
        for idx, line in enumerate(lines):
            bbox = self._merge_bboxes(bbox, line.bbox)
            line_spans = self._convert_spans(line.spans)
            if idx == 0:
                merged_spans = line_spans
            else:
                merged_spans = self._join_span_lists(merged_spans, line_spans)

        return HeadingElement(
            level=level,
            spans=self._merge_adjacent_spans(merged_spans),
            alignment=alignment,
            bbox=bbox,
        )

    def _classify_margin_line(
        self,
        line: ExtractedLine,
        page: ExtractedPage,
        top_limit: float,
        bottom_limit: float,
        header_patterns: Set[str],
        footer_patterns: Set[str],
    ) -> Optional[Literal["header", "footer"]]:
        norm = self._normalize_margin_text(line.text)
        if line.bbox.y0 <= top_limit:
            if norm in header_patterns or _PAGE_NUMBER_RE.match(line.text):
                return "header"
        if line.bbox.y1 >= bottom_limit:
            if norm in footer_patterns or _PAGE_NUMBER_RE.match(line.text):
                return "footer"
        return None

    def _is_header_or_footer_line(
        self,
        line: ExtractedLine,
        page: ExtractedPage,
        header_patterns: Set[str],
        footer_patterns: Set[str],
    ) -> bool:
        margin_ratio = self._settings.HEADER_FOOTER_MARGIN_RATIO
        return (
            self._classify_margin_line(
                line,
                page,
                page.height * margin_ratio,
                page.height * (1.0 - margin_ratio),
                header_patterns,
                footer_patterns,
            )
            is not None
        )

    def _build_header_footer(
        self,
        kind: Literal["header", "footer"],
        lines: List[ExtractedLine],
        content_left: float,
        content_right: float,
        page_width: float,
    ) -> Optional[HeaderFooterElement]:
        if not lines:
            return None
        lines_sorted = sorted(lines, key=lambda ln: (ln.bbox.y0, ln.bbox.x0))
        combined = " | ".join(
            " ".join(ln.text.split()) for ln in lines_sorted if ln.text.strip()
        )
        if not combined:
            return None
        align = self._detect_alignment(
            lines_sorted[0].bbox, content_left, content_right, page_width
        )
        return HeaderFooterElement(kind=kind, text=combined, alignment=align)

    @staticmethod
    def _estimate_content_bounds(
        lines: List[ExtractedLine], page: ExtractedPage
    ) -> Tuple[float, float]:
        """Estimate horizontal body margins for alignment detection."""
        default_left = page.width * 0.1
        default_right = page.width * 0.9
        if len(lines) < 3:
            return default_left, default_right

        lefts = sorted(line.bbox.x0 for line in lines)
        rights = sorted(line.bbox.x1 for line in lines)
        left_idx = max(0, int(len(lefts) * 0.1))
        right_idx = min(len(rights) - 1, int(len(rights) * 0.9))
        content_left = min(lefts[left_idx], default_left) if lefts[left_idx] < page.width * 0.25 else lefts[left_idx]
        content_right = max(rights[right_idx], default_right) if rights[right_idx] > page.width * 0.75 else rights[right_idx]
        if content_right <= content_left:
            return default_left, default_right
        return content_left, content_right

    @staticmethod
    def _detect_alignment(
        bbox: BBox,
        content_left: float,
        content_right: float,
        page_width: float,
    ) -> Alignment:
        content_width = max(content_right - content_left, 1.0)
        left_gap = bbox.x0 - content_left
        right_gap = content_right - bbox.x1
        line_width = bbox.width

        if line_width < content_width * 0.85:
            page_center = page_width / 2.0
            if (
                left_gap > 15.0
                and right_gap > 15.0
                and (
                    abs(left_gap - right_gap) <= max(18.0, content_width * 0.08)
                    or abs(bbox.center_x - page_center) <= 18.0
                )
            ):
                return "center"

            if left_gap > max(35.0, content_width * 0.25) and abs(right_gap) <= 20.0:
                return "right"

        return "left"

    @staticmethod
    def _matches_list_marker(text: str) -> Optional[Tuple[bool, str, int]]:
        """Detect unordered or ordered list prefixes and return (ordered, marker, content_start)."""
        ul_match = _UNORDERED_LIST_RE.match(text)
        if ul_match:
            marker = ul_match.group(1)
            start_idx = ul_match.start(2)
            return False, marker, start_idx

        ol_match = _ORDERED_LIST_RE.match(text)
        if ol_match:
            marker = ol_match.group(1)
            start_idx = ol_match.start(2)
            return True, marker, start_idx

        return None

    def _strip_prefix_from_spans(
        self, spans: List[ExtractedSpan], chars_to_strip: int
    ) -> List[InlineSpan]:
        """Remove list marker characters from the front of spans while preserving styles."""
        remaining_to_strip = chars_to_strip
        result: List[InlineSpan] = []

        for span in spans:
            text = span.text
            if remaining_to_strip > 0:
                if len(text) <= remaining_to_strip:
                    remaining_to_strip -= len(text)
                    continue
                text = text[remaining_to_strip:]
                remaining_to_strip = 0

            if text:
                result.append(
                    InlineSpan(
                        text=text,
                        is_bold=span.is_bold,
                        is_italic=span.is_italic,
                        is_monospace=span.is_monospace,
                        color_hex=span.color_hex,
                    )
                )

        return self._merge_adjacent_spans(result)

    @staticmethod
    def _convert_spans(spans: List[ExtractedSpan]) -> List[InlineSpan]:
        return [
            InlineSpan(
                text=s.text,
                is_bold=s.is_bold,
                is_italic=s.is_italic,
                is_monospace=s.is_monospace,
                color_hex=s.color_hex,
            )
            for s in spans
            if s.text
        ]

    def _join_span_lists(
        self, first: List[InlineSpan], second: List[InlineSpan]
    ) -> List[InlineSpan]:
        """Join two line span lists with clean spacing and de-hyphenation."""
        if not first:
            return self._merge_adjacent_spans(second)
        if not second:
            return self._merge_adjacent_spans(first)

        combined = [InlineSpan(**vars(s)) for s in first]
        last_text = combined[-1].text
        next_text = second[0].text

        if last_text.endswith("-") and len(last_text) >= 2 and last_text[-2].isalpha():
            combined[-1].text = last_text[:-1]
        elif not last_text.endswith((" ", "\t", "\n")) and not next_text.startswith(
            (" ", "\t", "\n")
        ):
            combined[-1].text = f"{last_text} "

        combined.extend(InlineSpan(**vars(s)) for s in second)
        return self._merge_adjacent_spans(combined)

    @staticmethod
    def _merge_adjacent_spans(spans: List[InlineSpan]) -> List[InlineSpan]:
        """Merge consecutive inline spans that share identical formatting."""
        merged: List[InlineSpan] = []
        for span in spans:
            if not span.text:
                continue
            if (
                merged
                and merged[-1].is_bold == span.is_bold
                and merged[-1].is_italic == span.is_italic
                and merged[-1].is_monospace == span.is_monospace
                and merged[-1].color_hex == span.color_hex
            ):
                merged[-1].text += span.text
            else:
                merged.append(
                    InlineSpan(
                        text=span.text,
                        is_bold=span.is_bold,
                        is_italic=span.is_italic,
                        is_monospace=span.is_monospace,
                        color_hex=span.color_hex,
                    )
                )
        return merged

    @staticmethod
    def _normalize_margin_text(text: str) -> str:
        collapsed = " ".join(text.split()).strip()
        if not collapsed:
            return ""
        return re.sub(r"\d+", "#", collapsed).lower()

    @staticmethod
    def _merge_bboxes(first: BBox, second: BBox) -> BBox:
        return BBox(
            x0=min(first.x0, second.x0),
            y0=min(first.y0, second.y0),
            x1=max(first.x1, second.x1),
            y1=max(first.y1, second.y1),
        )
