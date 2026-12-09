"""Pytest fixtures and programmatic PDF test data generators."""

from typing import Iterator

from fastapi.testclient import TestClient
import fitz
import pytest

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Provide isolated test settings."""
    return Settings(
        ENVIRONMENT="test",
        LOG_LEVEL="WARNING",
        MAX_UPLOAD_SIZE_MB=5,
        INCLUDE_DEFAULT_STYLES=True,
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    """Return a FastAPI TestClient wired with test settings."""
    app = create_app(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as test_client:
        yield test_client


def _draw_table(page: fitz.Page, x0: float, y0: float, rows: list[list[str]]) -> None:
    """Draw a bordered grid table on a PyMuPDF page so find_tables() detects it."""
    col_widths = [160.0, 120.0, 120.0]
    row_height = 24.0
    total_width = sum(col_widths)
    total_height = row_height * len(rows)

    # Outer border
    page.draw_rect(
        fitz.Rect(x0, y0, x0 + total_width, y0 + total_height),
        color=(0, 0, 0),
        width=0.8,
    )

    # Horizontal grid lines
    for r in range(1, len(rows)):
        y = y0 + r * row_height
        page.draw_line((x0, y), (x0 + total_width, y), color=(0, 0, 0), width=0.6)

    # Vertical grid lines
    curr_x = x0
    for w in col_widths[:-1]:
        curr_x += w
        page.draw_line((curr_x, y0), (curr_x, y0 + total_height), color=(0, 0, 0), width=0.6)

    # Cell text
    for r_idx, row in enumerate(rows):
        curr_x = x0
        for c_idx, cell_text in enumerate(row):
            fontname = "helv" if r_idx > 0 else "hebo"
            page.insert_text(
                (curr_x + 8, y0 + r_idx * row_height + 16),
                cell_text,
                fontsize=10.5,
                fontname=fontname,
            )
            curr_x += col_widths[c_idx]


@pytest.fixture
def structured_multipage_pdf_bytes() -> bytes:
    """Generate a rich multi-page structured PDF with headings, lists, table, styles, headers/footers."""
    doc = fitz.open()
    doc.set_metadata(
        {
            "title": "Quarterly Engineering Report",
            "author": "Platform Team",
            "subject": "Structured PDF Conversion Test",
        }
    )

    # --- Page 1 (A4: 595 x 842) ---
    p1 = doc.new_page(width=595, height=842)

    # Header
    p1.insert_text((50, 32), "Quarterly Engineering Report", fontsize=9, fontname="helv")

    # Centered H1 Title
    title_text = "Quarterly Engineering Summary"
    title_width = fitz.get_text_length(title_text, fontname="hebo", fontsize=22)
    p1.insert_text(
        ((595 - title_width) / 2, 95),
        title_text,
        fontsize=22,
        fontname="hebo",
    )

    # H2 Section Heading
    p1.insert_text((50, 140), "1. Executive Overview", fontsize=15, fontname="hebo")

    # Paragraph with normal, bold, italic, and HTML special characters
    p1.insert_text(
        (50, 170),
        "This report outlines key metrics & milestones for ",
        fontsize=11,
        fontname="helv",
    )
    x_cursor = 50 + fitz.get_text_length(
        "This report outlines key metrics & milestones for ", fontname="helv", fontsize=11
    )
    p1.insert_text((x_cursor, 170), "core services", fontsize=11, fontname="hebo")
    x_cursor += fitz.get_text_length("core services", fontname="hebo", fontsize=11)
    p1.insert_text((x_cursor, 170), " and ", fontsize=11, fontname="helv")
    x_cursor += fitz.get_text_length(" and ", fontname="helv", fontsize=11)
    p1.insert_text((x_cursor, 170), "reliability", fontsize=11, fontname="heit")

    p1.insert_text(
        (50, 186),
        "including safe handling of <script>alert('xss')</script> tokens.",
        fontsize=11,
        fontname="helv",
    )

    # Unordered list
    p1.insert_text((50, 220), "Key Deliverables", fontsize=13, fontname="hebo")
    p1.insert_text((65, 244), "• Automated CI/CD pipelines", fontsize=11, fontname="helv")
    p1.insert_text((65, 262), "• Zero-downtime deployments", fontsize=11, fontname="helv")
    p1.insert_text((65, 280), "• Structured API observability", fontsize=11, fontname="helv")

    # Ordered list
    p1.insert_text((50, 315), "Rollout Phases", fontsize=13, fontname="hebo")
    p1.insert_text((65, 339), "1. Staging verification", fontsize=11, fontname="helv")
    p1.insert_text((65, 357), "2. Canary production release", fontsize=11, fontname="helv")

    # Table
    table_rows = [
        ["Metric", "Q1", "Q2"],
        ["Latency (p95)", "140 ms", "95 ms"],
        ["Availability", "99.95%", "99.99%"],
    ]
    _draw_table(p1, x0=50, y0=400, rows=table_rows)

    # Footer
    p1.insert_text((50, 815), "Page 1 of 2", fontsize=9, fontname="helv")

    # --- Page 2 ---
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((50, 32), "Quarterly Engineering Report", fontsize=9, fontname="helv")
    p2.insert_text((50, 100), "Appendix & Sign-off", fontsize=15, fontname="hebo")

    centered_note = "Prepared for Architecture Review"
    centered_w = fitz.get_text_length(centered_note, fontname="helv", fontsize=11)
    p2.insert_text(((595 - centered_w) / 2, 145), centered_note, fontsize=11, fontname="helv")

    right_note = "Approved by VP Engineering"
    right_w = fitz.get_text_length(right_note, fontname="helv", fontsize=11)
    p2.insert_text((545 - right_w, 185), right_note, fontsize=11, fontname="helv")

    p2.insert_text((50, 815), "Page 2 of 2", fontsize=9, fontname="helv")

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture
def scanned_pdf_bytes() -> bytes:
    """Generate a PDF containing an embedded raster image and zero text layer."""
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)

    # Create a tiny 10x10 PNG pixmap in memory and insert it as a scanned image
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 10, 10), False)
    pix.set_rect(pix.irect, (200, 200, 200))
    page.insert_image(fitz.Rect(50, 50, 350, 350), stream=pix.tobytes("png"))

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
