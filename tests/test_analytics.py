import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://localhost/shortener")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")

from url_shortener import api
from url_shortener.database import AsyncSessionLocal

pytestmark = pytest.mark.anyio
PATH = "/api/v1/links/abc1234/analytics"


@pytest.fixture
def anyio_backend():
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("ENABLE_DEV_ANALYTICS", "1")
    async with AsyncClient(transport=ASGITransport(app=api.app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db(monkeypatch):
    if os.getenv("RUN_ANALYTICS_TESTS") != "1":
        pytest.skip("Set RUN_ANALYTICS_TESTS=1 with a migrated local PostgreSQL database")
    async with AsyncSessionLocal() as session:
        # Temporary tables shadow the real tables only on this connection.
        await session.execute(text("CREATE TEMP TABLE links (LIKE public.links INCLUDING ALL)"))
        await session.execute(text("CREATE TEMP TABLE click_events (LIKE public.click_events INCLUDING ALL)"))
        await session.execute(text("SET LOCAL TIME ZONE 'Asia/Kolkata'"))
        await session.execute(text("""
            INSERT INTO links (short_code, original_url)
            VALUES ('abc1234', 'https://example.com'), ('empty', 'https://example.org')
        """))
        await session.execute(text("""
            INSERT INTO click_events (event_id, short_code, clicked_at, referrer_domain) VALUES
            (gen_random_uuid(), 'abc1234', '2026-01-01 23:59:59.999999+00', NULL),
            (gen_random_uuid(), 'abc1234', '2026-01-02 00:00+00', ''),
            (gen_random_uuid(), 'abc1234', '2026-01-02 12:00+00', 'news.com'),
            (gen_random_uuid(), 'other', '2026-01-02 12:00+00', NULL)
        """))
        monkeypatch.setitem(api.app.dependency_overrides, api.get_async_db, lambda: session)
        yield session
    await api.async_engine.dispose()


async def test_analytics(client, db):
    response = await client.get(PATH)
    assert response.status_code == 200
    data = response.json()
    assert data["short_code"] == "abc1234"
    assert data["total_clicks"] == 3
    assert data["daily_clicks"] == [
        {"date": "2026-01-01", "clicks": 1}, {"date": "2026-01-02", "clicks": 2}
    ]
    assert data["top_referrers"] == [
        {"referrer_domain": "unknown", "clicks": 2},
        {"referrer_domain": "news.com", "clicks": 1},
    ]


async def test_top_ten(client, db):
    await db.execute(text("""
        INSERT INTO click_events (event_id, short_code, clicked_at, referrer_domain)
        SELECT gen_random_uuid(), 'abc1234', now(), 'site' || i FROM generate_series(1, 12) i
    """))
    data = (await client.get(PATH)).json()
    assert len(data["top_referrers"]) == 10
    assert data["top_referrers"][0]["referrer_domain"] == "unknown"
    assert data["total_clicks"] == 15


async def test_missing(client, db):
    assert (await client.get(PATH.replace("abc1234", "missing"))).status_code == 404


async def test_empty(client, db):
    assert (await client.get(PATH.replace("abc1234", "empty"))).json() == {
        "short_code": "empty", "total_clicks": 0, "daily_clicks": [], "top_referrers": []
    }


@pytest.mark.parametrize("query,count", [
    ("start_date=2026-01-02", 2),
    ("end_date=2026-01-01", 1),
    ("start_date=2026-01-01&end_date=2026-01-01", 1),
    ("start_date=2026-01-03", 0),
])
async def test_dates(client, db, query, count):
    data = (await client.get(f"{PATH}?{query}")).json()
    assert data["total_clicks"] == count
    assert sum(row["clicks"] for row in data["top_referrers"]) == count


@pytest.mark.parametrize("query", ["start_date=bad", "start_date=2026-01-02&end_date=2026-01-01"])
async def test_invalid_dates(client, query):
    assert (await client.get(f"{PATH}?{query}")).status_code == 422


async def test_disabled(client, monkeypatch):
    monkeypatch.delenv("ENABLE_DEV_ANALYTICS")
    assert (await client.get(PATH)).status_code == 404
