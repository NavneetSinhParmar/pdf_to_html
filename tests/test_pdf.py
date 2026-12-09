"""Unit and integration tests for the PDF to HTML conversion endpoint."""

import glob
import os
import tempfile

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


def test_convert_structured_multipage_pdf(
    client: TestClient, structured_multipage_pdf_bytes: bytes
) -> None:
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("quarterly_report.pdf", structured_multipage_pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200

    data = response.json()
    assert data["success"] is True
    assert data["filename"] == "quarterly_report.pdf"
    assert data["content_type"] == "text/html"
    assert data["total_pages"] == 2
    assert data["metadata"]["title"] == "Quarterly Engineering Report"
    assert data["metadata"]["author"] == "Platform Team"
    assert data["metadata"]["headings_count"] >= 3
    assert data["metadata"]["lists_count"] >= 2
    assert data["metadata"]["tables_count"] == 1

    soup = BeautifulSoup(data["html"], "html.parser")

    # Pages and page break
    pages = soup.select("section.pdf-page")
    assert len(pages) == 2
    assert len(soup.select("hr.page-break")) == 1

    # Headings hierarchy & centered H1
    h1 = soup.find("h1")
    assert h1 is not None
    assert "Quarterly Engineering Summary" in h1.get_text()
    assert "align-center" in (h1.get("class") or [])

    h2_texts = [h.get_text(strip=True) for h in soup.find_all("h2")]
    assert any("1. Executive Overview" in t for t in h2_texts)
    assert any("Appendix & Sign-off" in t for t in h2_texts)

    # Inline formatting (bold & italic) and XSS escaping
    strong_texts = [el.get_text(strip=True) for el in soup.find_all("strong")]
    em_texts = [el.get_text(strip=True) for el in soup.find_all("em")]
    assert "core services" in strong_texts
    assert "reliability" in em_texts
    assert soup.find("script") is None
    assert "<script>alert('xss')</script>" in soup.get_text()

    # Unordered & ordered lists (markers stripped cleanly)
    ul_items = [li.get_text(strip=True) for li in soup.select("ul li")]
    assert ul_items == [
        "Automated CI/CD pipelines",
        "Zero-downtime deployments",
        "Structured API observability",
    ]
    ol_items = [li.get_text(strip=True) for li in soup.select("ol li")]
    assert ol_items == [
        "Staging verification",
        "Canary production release",
    ]

    # Table structure & no duplicate table text in paragraphs
    table = soup.find("table")
    assert table is not None
    headers = [th.get_text(strip=True) for th in table.select("thead th")]
    assert headers == ["Metric", "Q1", "Q2"]
    body_cells = [td.get_text(strip=True) for td in table.select("tbody td")]
    assert "140 ms" in body_cells
    assert "99.99%" in body_cells

    paragraph_text = " ".join(p.get_text() for p in soup.find_all("p"))
    assert "140 ms" not in paragraph_text

    # Headers and footers
    page_headers = [h.get_text(strip=True) for h in soup.select("header.page-header")]
    page_footers = [f.get_text(strip=True) for f in soup.select("footer.page-footer")]
    assert len(page_headers) == 2
    assert len(page_footers) == 2
    assert "Page 1 of 2" in page_footers[0]
    assert "Page 2 of 2" in page_footers[1]

    # Alignment on Page 2
    assert any(
        "Prepared for Architecture Review" in el.get_text()
        and "align-center" in (el.get("class") or [])
        for el in pages[1].find_all("p")
    )
    assert any(
        "Approved by VP Engineering" in el.get_text()
        and "align-right" in (el.get("class") or [])
        for el in pages[1].find_all("p")
    )


def test_convert_without_embedded_styles(
    client: TestClient, structured_multipage_pdf_bytes: bytes
) -> None:
    response = client.post(
        "/api/v1/pdf/convert?include_styles=false",
        files={"file": ("sample.pdf", structured_multipage_pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200
    soup = BeautifulSoup(response.json()["html"], "html.parser")
    assert soup.find("style") is None


def test_empty_pdf_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "empty_file"


def test_invalid_mime_type_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert response.status_code == 415
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "invalid_mime_type"


def test_invalid_magic_bytes_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("fake.pdf", b"NOT_A_PDF_HEADER_CONTENT", "application/pdf")},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "invalid_pdf"


def test_corrupted_pdf_rejected(client: TestClient) -> None:
    corrupt_bytes = b"%PDF-1.7\n%corrupted-binary-stream-without-xref-or-trailer"
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("corrupt.pdf", corrupt_bytes, "application/pdf")},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "corrupted_pdf"


def test_scanned_pdf_returns_ocr_required(
    client: TestClient, scanned_pdf_bytes: bytes
) -> None:
    response = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("scan.pdf", scanned_pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 422
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "ocr_required"
    assert payload["details"]["ocr_required"] is True
    assert "OCR" in payload["detail"]


def test_oversized_pdf_rejected() -> None:
    tiny_limit_settings = Settings(ENVIRONMENT="test", MAX_UPLOAD_SIZE_MB=1)
    app = create_app(settings=tiny_limit_settings)
    app.dependency_overrides[get_settings] = lambda: tiny_limit_settings

    oversized_payload = b"%PDF-1.7\n" + (b"0" * (1024 * 1024 + 128))
    with TestClient(app) as limited_client:
        response = limited_client.post(
            "/api/v1/pdf/convert",
            files={"file": ("large.pdf", oversized_payload, "application/pdf")},
        )

    assert response.status_code == 413
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "file_too_large"


def test_temporary_files_are_cleaned_up(
    client: TestClient, structured_multipage_pdf_bytes: bytes
) -> None:
    pattern = os.path.join(tempfile.gettempdir(), "pdf2html_*.pdf")
    before = set(glob.glob(pattern))

    ok_resp = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("clean.pdf", structured_multipage_pdf_bytes, "application/pdf")},
    )
    assert ok_resp.status_code == 200

    err_resp = client.post(
        "/api/v1/pdf/convert",
        files={"file": ("bad.pdf", b"%PDF-1.7\nbroken", "application/pdf")},
    )
    assert err_resp.status_code == 400

    after = set(glob.glob(pattern))
    assert after == before
