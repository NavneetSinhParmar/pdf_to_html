"""Unit and integration tests for health and API metadata endpoints."""

from fastapi.testclient import TestClient


def test_api_v1_info(client: TestClient) -> None:
    response = client.get("/api/v1/")
    assert response.status_code == 200

    payload = response.json()
    assert payload["app_name"] == "Structured PDF to HTML Converter API"
    assert payload["version"] == "1.0.0"
    assert payload["docs_url"] == "/docs"
    assert payload["health_url"] == "/api/v1/health"
    assert payload["convert_url"] == "/api/v1/pdf/convert"


def test_health_check(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["app_name"] == "Structured PDF to HTML Converter API"
    assert payload["environment"] == "test"
    assert "timestamp" in payload
