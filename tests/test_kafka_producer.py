import json
import os
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/shortener")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")

from url_shortener import api, kafka_producer

URL = "https://example.com/product/1"


@pytest.fixture
def dependencies(monkeypatch):
    producer = AsyncMock()
    monkeypatch.setattr(kafka_producer, "AIOKafkaProducer", Mock(return_value=producer))
    monkeypatch.setenv("KAFKA_TOPIC", "test-clicks")
    monkeypatch.setattr(api, "get_cached_url", AsyncMock(return_value=URL))
    monkeypatch.setattr(api, "cache_url", AsyncMock())
    lock = AsyncMock()
    lock.acquire.return_value = True
    monkeypatch.setattr(api, "get_cache_lock", Mock(return_value=lock))
    db = AsyncMock()
    db.execute.return_value = Mock()
    db.execute.return_value.scalar_one_or_none.return_value = URL
    api.app.dependency_overrides[api.get_async_db] = lambda: db
    yield producer, db
    api.app.dependency_overrides.pop(api.get_async_db)


@pytest.mark.parametrize("hit", [True, False])
def test_click(dependencies, hit):
    producer, db = dependencies
    api.get_cached_url.return_value = URL if hit else None
    with TestClient(api.app) as client:
        response = client.get("/LT00001", follow_redirects=False, headers={
            "Referer": "https://news.example.org:8080/a?private=1",
            "User-Agent": "test-agent",
        })
    assert response.status_code == 302 and response.headers["location"] == URL
    if hit:
        db.execute.assert_not_awaited()
    else:
        db.execute.assert_awaited_once()
        api.cache_url.assert_awaited_once_with("LT00001", URL)
    assert response.headers["cache-control"] == "no-store"
    producer.send_and_wait.assert_awaited_once()
    args, kwargs = producer.send_and_wait.await_args
    assert args == ("test-clicks",)
    event = json.loads(kwargs["value"])
    assert str(UUID(event["event_id"])).encode() == kwargs["key"]
    assert datetime.fromisoformat(event["clicked_at"]).utcoffset() == timedelta(0)
    assert event["short_code"] == "LT00001"
    assert event["referrer_domain"] == "news.example.org"
    assert event["user_agent"] == "test-agent"
    producer.stop.assert_awaited_once()


def test_unknown_link(dependencies):
    producer, db = dependencies
    api.get_cached_url.return_value = None
    db.execute.return_value.scalar_one_or_none.return_value = None
    with TestClient(api.app) as client:
        assert client.get("/missing").status_code == 404
    producer.send_and_wait.assert_not_awaited()


@pytest.mark.parametrize("failure", ["start", "send_and_wait"])
def test_kafka_down(dependencies, failure):
    producer, _ = dependencies
    getattr(producer, failure).side_effect = ConnectionError()
    with TestClient(api.app) as client:
        response = client.get("/LT00001", follow_redirects=False)
        assert response.status_code == 302
        assert response.headers["location"] == URL
    assert producer.start.await_count >= 1
    assert producer.stop.await_count == producer.start.await_count


@pytest.mark.parametrize("value", [None, "broken", "http://[", "http://127.0.0.1/"])
def test_invalid_referrer(value):
    assert kafka_producer.referrer_domain(value) is None

def test_cache_filled_while_waiting(dependencies):
    producer, db = dependencies
    api.get_cached_url.side_effect = [None, URL]
    with TestClient(api.app) as client:
        assert client.get("/LT00001", follow_redirects=False).status_code == 302
    db.execute.assert_not_awaited()
    api.get_cache_lock.return_value.release.assert_awaited_once()
    producer.send_and_wait.assert_awaited_once()


def test_lock_failure_falls_back_to_db(dependencies):
    producer, db = dependencies
    api.get_cached_url.return_value = None
    api.get_cache_lock.return_value.acquire.side_effect = api.RedisError()
    with TestClient(api.app) as client:
        assert client.get("/LT00001", follow_redirects=False).status_code == 302
    db.execute.assert_awaited_once()
    api.get_cache_lock.return_value.release.assert_not_awaited()
    producer.send_and_wait.assert_awaited_once()
