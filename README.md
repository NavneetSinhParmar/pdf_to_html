# Structured PDF to HTML Converter API

A production-ready REST API built with **Python 3.12+**, **FastAPI**, **PyMuPDF (fitz)**, **BeautifulSoup4**, and **Docker** that converts digital, structured PDF documents into clean, semantic HTML5.

---

## Project Overview

Unlike naive text-dump converters that wrap everything in `<p>` tags, this service analyzes PDF layout primitives—text blocks, spans, font sizes, font flags (bold/italic/monospace), bounding-box coordinates, and vector/ruled tables—to reconstruct the document's logical hierarchy:

- **Headings (`<h1>` – `<h6>`)**: Dynamically ranked from document font-size distribution and standalone bold styling.
- **Paragraphs (`<p>`)**: Multi-line paragraph merging with de-hyphenation and inline `<strong>`, `<em>`, and `<code>` preservation.
- **Lists (`<ul>` / `<ol>`)**: Bullet and numbered marker detection with marker stripping, continuation-line merging, and inline styling.
- **Tables (`<table>`, `<thead>`, `<tbody>`, `<th>`, `<td>`)**: Detected via PyMuPDF `find_tables()` and filtered out of body text lines to prevent duplicate rendering.
- **Text Alignment**: Infers `left`, `center`, `right`, and `justify` alignment from coordinate geometry relative to page/content margins.
- **Headers & Footers**: Identifies repeating top/bottom margin text across pages and page numbering patterns (`<header>`, `<footer>`).
- **Multi-Page Support**: Emits per-page `<section class="pdf-page">` wrappers separated by `<hr class="page-break" />`.
- **Scanned PDF Detection & Extensible OCR**: Rejects image-only PDFs with HTTP `422` (`ocr_required`) and provides a `BaseOCRProcessor` interface for plugging in OCR backends later.

---

## Architecture

```
pdf-to-html-api/
├── app/
│   ├── main.py                      # FastAPI factory, CORS, global exception handlers
│   ├── api/v1/
│   │   ├── router.py                # API v1 router aggregation
│   │   └── endpoints/
│   │       ├── health.py            # GET /api/v1/ and GET /api/v1/health
│   │       └── pdf.py               # POST /api/v1/pdf/convert
│   ├── core/
│   │   ├── config.py                # Pydantic Settings loaded from environment/.env
│   │   ├── exceptions.py            # Typed domain & HTTP error hierarchy
│   │   └── logging.py               # Structured logging configuration
│   ├── schemas/
│   │   └── pdf.py                   # Request/response Pydantic models
│   ├── services/
│   │   ├── pdf_extractor.py         # PyMuPDF text/font/coordinate/table extraction & OCR hook
│   │   ├── structure_detector.py    # Semantic classification (headings, lists, alignment, headers/footers)
│   │   ├── html_generator.py        # Escaped semantic HTML5 + BeautifulSoup4 DOM validation
│   │   └── converter.py             # End-to-end orchestration & timing metrics
│   └── utils/
│       └── validators.py            # MIME, extension, size-limit, %PDF- magic-byte validation & temp cleanup
├── tests/
│   ├── conftest.py                  # Programmatic PDF generators & test fixtures
│   ├── test_health.py               # Health & info endpoint tests
│   └── test_pdf.py                  # Conversion, layout, security, & error-path tests
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .env.example
└── README.md
```

### Processing Pipeline

1. **Upload Validation (`app/utils/validators.py`)**: Streams the multipart upload into a temporary file while checking extension, MIME type, maximum size (`MAX_UPLOAD_SIZE_MB`), non-empty content, and `%PDF-` magic bytes. Guarantees temporary file deletion in a `finally` block.
2. **Layout Extraction (`app/services/pdf_extractor.py`)**: Extracts tables first via `page.find_tables()`, then extracts text blocks/lines/spans via `page.get_text("dict")`, excluding lines overlapping detected tables. Checks character count to detect scanned PDFs.
3. **Structure Detection (`app/services/structure_detector.py`)**: Computes global body font size, identifies repeating headers/footers, ranks heading font tiers, groups list items, merges wrapped lines into paragraphs, and calculates line/paragraph alignment.
4. **HTML Generation (`app/services/html_generator.py`)**: Escapes all dynamic content (`html.escape`), builds clean HTML5 with optional responsive print-friendly CSS, and validates the DOM with BeautifulSoup4.

---

## Local Development Setup

### Prerequisites

- Python **3.12+** (verified on Python 3.12 / 3.13)
- `pip`

### Installation

```bash
# 1. Navigate to project root
cd pdf-to-html-api

# 2. Create and activate a virtual environment
python -m venv .venv

# Linux / macOS:
source .venv/bin/activate

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) Configure environment variables
cp .env.example .env
```

### Running Locally

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- API Base: `http://localhost:8000/api/v1/`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### Running Tests

```bash
pytest -v
```

---

## API Documentation

### 1. Application Info

- **GET** `/api/v1/`

**Response (`200 OK`):**

```json
{
  "app_name": "Structured PDF to HTML Converter API",
  "version": "1.0.0",
  "description": "Production-ready REST API that converts structured PDF documents into clean, semantic HTML...",
  "docs_url": "/docs",
  "health_url": "/api/v1/health",
  "convert_url": "/api/v1/pdf/convert"
}
```

### 2. Health Check

- **GET** `/api/v1/health`

**Response (`200 OK`):**

```json
{
  "status": "healthy",
  "app_name": "Structured PDF to HTML Converter API",
  "version": "1.0.0",
  "environment": "production",
  "timestamp": "2026-12-08T15:54:00Z"
}
```

### 3. Convert PDF to HTML

- **POST** `/api/v1/pdf/convert`
- **Content-Type:** `multipart/form-data`
- **Form Field:** `file` (required, `.pdf`)
- **Query Parameter:** `include_styles` (optional boolean, overrides `INCLUDE_DEFAULT_STYLES`)

**cURL Example:**

```bash
curl -X POST "http://localhost:8000/api/v1/pdf/convert" \
  -F "file=@sample.pdf;type=application/pdf"
```

**Success Response (`200 OK`):**

```json
{
  "success": true,
  "filename": "sample.pdf",
  "content_type": "text/html",
  "total_pages": 2,
  "html": "<!DOCTYPE html>\n<html lang=\"en\">...</html>",
  "metadata": {
    "title": "Quarterly Engineering Report",
    "author": "Platform Team",
    "subject": null,
    "headings_count": 3,
    "paragraphs_count": 4,
    "lists_count": 2,
    "tables_count": 1,
    "headers_count": 2,
    "footers_count": 2,
    "processing_time_ms": 18.42
  }
}
```

**Error Status Codes:**

| Status | `error_code` | Cause |
| :--- | :--- | :--- |
| `400` | `empty_file` | Uploaded file is 0 bytes |
| `400` | `invalid_pdf` | Missing `%PDF-` magic-byte header |
| `400` | `corrupted_pdf` | Damaged, truncated, or password-protected PDF |
| `413` | `file_too_large` | File exceeds `MAX_UPLOAD_SIZE_MB` |
| `415` | `invalid_mime_type` | Non-PDF MIME type or extension |
| `422` | `ocr_required` | Scanned/image-only PDF without extractable text |

---

## Docker Build & Deployment

### Build and Start with Docker Compose

```bash
docker compose up --build -d
```

Verify container health and logs:

```bash
docker compose ps
docker compose logs -f pdf-to-html-api
```

Stop the service:

```bash
docker compose down
```

### Manual Docker Build & Run

```bash
docker build -t pdf-to-html-api:latest .
docker run -d \
  --name pdf-to-html-api \
  -p 8000:8000 \
  -e MAX_UPLOAD_SIZE_MB=25 \
  pdf-to-html-api:latest
```

Once running:
- API Root: `http://localhost:8000/api/v1/`
- Health Check: `http://localhost:8000/api/v1/health`
- Swagger Docs: `http://localhost:8000/docs`

---

## Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `APP_NAME` | `Structured PDF to HTML Converter API` | Application display name |
| `APP_VERSION` | `1.0.0` | API semantic version |
| `API_V1_PREFIX` | `/api/v1` | URL prefix for v1 routes |
| `ENVIRONMENT` | `production` | Runtime environment identifier |
| `DEBUG` | `false` | Debug mode flag |
| `LOG_LEVEL` | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `HOST` | `0.0.0.0` | Uvicorn bind host |
| `PORT` | `8000` | Uvicorn bind port |
| `MAX_UPLOAD_SIZE_MB` | `20` | Maximum allowed PDF upload size in megabytes |
| `ALLOWED_MIME_TYPES` | `["application/pdf","application/x-pdf"]` | JSON array of accepted MIME types |
| `HEADER_FOOTER_MARGIN_RATIO` | `0.08` | Top/bottom page height ratio for header/footer detection |
| `MIN_TEXT_LENGTH_FOR_DIGITAL_PDF` | `10` | Minimum extracted characters before classifying as scanned PDF |
| `HEADING_SIZE_RATIO_THRESHOLD` | `1.15` | Font size ratio over body font size to classify headings |
| `TABLE_OVERLAP_THRESHOLD` | `0.45` | Minimum overlap ratio to exclude table text from regular lines |
| `PRETTY_PRINT_HTML` | `true` | Validate/sanitize HTML DOM via BeautifulSoup4 |
| `INCLUDE_DEFAULT_STYLES` | `true` | Embed default clean CSS styles in generated HTML |
| `CORS_ORIGINS` | `["*"]` | Allowed CORS origins |

---

## Troubleshooting

- **`415 Unsupported Media Type` when testing with cURL:** Ensure the multipart MIME type is set explicitly if your cURL client guesses `application/octet-stream`: `-F "file=@doc.pdf;type=application/pdf"`.
- **`422 Unprocessable Entity (ocr_required)`:** The PDF contains scanned images without an embedded text layer. Implement `BaseOCRProcessor` in `app/services/pdf_extractor.py` (e.g., backed by Tesseract or PaddleOCR) and pass it into `PDFExtractor`.
- **Borderless tables not detected:** PyMuPDF's `find_tables()` detects ruled/grid tables reliably; borderless whitespace-aligned tables may fall back to structured paragraphs.
- **Port 8000 already in use:** Override `PORT` in `.env` or pass `PORT=8080 docker compose up -d`.
