import os

from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/shortener")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")

from url_shortener.api import app


def test_metrics_are_normalized_and_exclude_scrapes(monkeypatch):
    monkeypatch.setenv("ENABLE_DEV_ANALYTICS", "1")
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/links/ZZ98765/analytics?start_date=bad").status_code == 422
    response = client.get("/metrics")
    assert response.status_code == 200
    assert 'route="/health",status="200"' in response.text
    assert 'route="/api/v1/links/{short_code}/analytics",status="422"' in response.text
    assert 'route="/metrics"' not in response.text
    assert "ZZ98765" not in response.text
    assert "shortener_request_seconds_bucket" in response.text
