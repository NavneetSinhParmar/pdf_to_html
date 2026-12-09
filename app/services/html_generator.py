"""Clean, safe, semantic HTML5 generation from structured PDF documents."""

import html
import logging
from typing import List

from bs4 import BeautifulSoup

from app.core.config import Settings
from app.services.structure_detector import (
    DocumentElement,
    HeadingElement,
    InlineSpan,
    ListElement,
    PageStructure,
    ParagraphElement,
    StructuredDocument,
    TableElement,
)

logger = logging.getLogger(__name__)

_DEFAULT_CSS = """
    :root {
      color-scheme: light;
    }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.6;
      color: #1f2937;
      background-color: #f8fafc;
      margin: 0;
      padding: 2rem 1rem;
    }
    main.pdf-document {
      max-width: 900px;
      margin: 0 auto;
    }
    section.pdf-page {
      background-color: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 2.5rem 3rem;
      margin-bottom: 1.5rem;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
    }
    header.page-header,
    footer.page-footer {
      font-size: 0.85rem;
      color: #64748b;
      padding: 0.5rem 0;
    }
    header.page-header {
      border-bottom: 1px solid #e2e8f0;
      margin-bottom: 1.5rem;
    }
    footer.page-footer {
      border-top: 1px solid #e2e8f0;
      margin-top: 1.5rem;
    }
    h1, h2, h3, h4, h5, h6 {
      color: #0f172a;
      line-height: 1.25;
      margin: 1.25rem 0 0.65rem;
    }
    h1 { font-size: 1.9rem; }
    h2 { font-size: 1.5rem; }
    h3 { font-size: 1.25rem; }
    h4 { font-size: 1.1rem; }
    p {
      margin: 0 0 0.9rem;
    }
    ul, ol {
      margin: 0.5rem 0 1rem;
      padding-left: 1.75rem;
    }
    li {
      margin-bottom: 0.35rem;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      margin: 1.25rem 0;
      font-size: 0.95rem;
    }
    th, td {
      border: 1px solid #cbd5e1;
      padding: 0.55rem 0.75rem;
      text-align: left;
      vertical-align: top;
    }
    thead th {
      background-color: #f1f5f9;
      font-weight: 600;
    }
    .align-left { text-align: left; }
    .align-center { text-align: center; }
    .align-right { text-align: right; }
    .align-justify { text-align: justify; }
    hr.page-break {
      border: 0;
      border-top: 2px dashed #cbd5e1;
      margin: 1.5rem 0;
      page-break-after: always;
      break-after: page;
    }
    @media print {
      body { background: #ffffff; padding: 0; }
      section.pdf-page { border: none; box-shadow: none; margin: 0; padding: 0; }
      hr.page-break { visibility: hidden; margin: 0; }
    }
""".strip()


class HTMLGenerator:
    """Renders a StructuredDocument into sanitized, semantic HTML5."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def generate(
        self,
        document: StructuredDocument,
        fallback_title: str = "Converted PDF Document",
        include_styles: bool = True,
    ) -> str:
        """Render the complete HTML5 string for the given StructuredDocument."""
        doc_title = html.escape(document.title or fallback_title)
        meta_tags: List[str] = [
            '<meta charset="UTF-8" />',
            '<meta name="viewport" content="width=device-width, initial-scale=1.0" />',
            '<meta name="generator" content="Structured PDF to HTML Converter API" />',
        ]
        if document.author:
            meta_tags.append(
                f'<meta name="author" content="{html.escape(document.author, quote=True)}" />'
            )
        if document.subject:
            meta_tags.append(
                f'<meta name="description" content="{html.escape(document.subject, quote=True)}" />'
            )

        style_block = f"<style>\n{_DEFAULT_CSS}\n</style>" if include_styles else ""

        pages_html: List[str] = []
        for idx, page in enumerate(document.pages):
            pages_html.append(self._render_page(page))
            if idx < len(document.pages) - 1:
                pages_html.append(
                    f'<hr class="page-break" data-after-page="{page.page_number}" />'
                )

        body_inner = "\n".join(pages_html)
        raw_html = (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            + "\n".join(meta_tags)
            + f"\n<title>{doc_title}</title>\n"
            + (f"{style_block}\n" if style_block else "")
            + "</head>\n"
            "<body>\n"
            f'<main class="pdf-document" data-total-pages="{document.total_pages}">\n'
            f"{body_inner}\n"
            "</main>\n"
            "</body>\n"
            "</html>"
        )

        if self._settings.PRETTY_PRINT_HTML:
            return self._normalize_with_bs4(raw_html)
        return raw_html

    def _render_page(self, page: PageStructure) -> str:
        parts: List[str] = [
            f'<section class="pdf-page" data-page="{page.page_number}">'
        ]

        if page.header:
            parts.append(
                f'<header class="page-header align-{page.header.alignment}">'
                f"{html.escape(page.header.text)}</header>"
            )

        for element in page.elements:
            parts.append(self._render_element(element))

        if page.footer:
            parts.append(
                f'<footer class="page-footer align-{page.footer.alignment}">'
                f"{html.escape(page.footer.text)}</footer>"
            )

        parts.append("</section>")
        return "\n".join(parts)

    def _render_element(self, element: DocumentElement) -> str:
        if isinstance(element, HeadingElement):
            level = max(1, min(6, element.level))
            inner = self._render_inline_spans(element.spans)
            align_cls = self._alignment_class(element.alignment)
            return f"<h{level}{align_cls}>{inner}</h{level}>"

        if isinstance(element, ParagraphElement):
            inner = self._render_inline_spans(element.spans)
            align_cls = self._alignment_class(element.alignment)
            return f"<p{align_cls}>{inner}</p>"

        if isinstance(element, ListElement):
            tag = "ol" if element.ordered else "ul"
            items_html = "".join(
                f"<li>{self._render_inline_spans(item.spans)}</li>"
                for item in element.items
            )
            return f"<{tag}>{items_html}</{tag}>"

        if isinstance(element, TableElement):
            return self._render_table(element)

        return ""

    def _render_table(self, table: TableElement) -> str:
        if not table.rows:
            return ""

        parts: List[str] = ["<table>"]
        start_body_idx = 0

        if table.has_header and len(table.rows) >= 1:
            header_cells = "".join(
                f"<th>{html.escape(cell)}</th>" for cell in table.rows[0]
            )
            parts.append(f"<thead><tr>{header_cells}</tr></thead>")
            start_body_idx = 1

        body_rows = table.rows[start_body_idx:]
        if body_rows:
            parts.append("<tbody>")
            for row in body_rows:
                cells_html = "".join(f"<td>{html.escape(cell)}</td>" for cell in row)
                parts.append(f"<tr>{cells_html}</tr>")
            parts.append("</tbody>")

        parts.append("</table>")
        return "".join(parts)

    @staticmethod
    def _render_inline_spans(spans: List[InlineSpan]) -> str:
        chunks: List[str] = []
        for span in spans:
            escaped = html.escape(span.text)
            if not escaped:
                continue
            content = escaped
            if span.is_monospace:
                content = f"<code>{content}</code>"
            if span.is_italic:
                content = f"<em>{content}</em>"
            if span.is_bold:
                content = f"<strong>{content}</strong>"
            chunks.append(content)
        return "".join(chunks).strip()

    @staticmethod
    def _alignment_class(alignment: str) -> str:
        if alignment in ("center", "right", "justify"):
            return f' class="align-{alignment}"'
        return ""

    @staticmethod
    def _normalize_with_bs4(raw_html: str) -> str:
        """Validate and sanitize the generated HTML DOM using BeautifulSoup4."""
        soup = BeautifulSoup(raw_html, "html.parser")
        for unsafe in soup(["script", "iframe", "object", "embed"]):
            unsafe.decompose()
        return str(soup)
