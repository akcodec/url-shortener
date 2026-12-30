import os
import secrets
import string
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import AnyHttpUrl, BaseModel
from redis.exceptions import RedisError
from sqlalchemy import Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from url_shortener import metrics
from url_shortener.cache import async_redis_client, cache_url, get_cache_lock, get_cached_url, redis_client
from url_shortener.database import async_engine, engine, get_async_db, get_db
from url_shortener.kafka_producer import ClickPublisher
from url_shortener.models import ClickEvent, Link
from url_shortener.rate__limiter import enforce_create_limit


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.publisher = ClickPublisher()
    try:
        yield
    finally:
        await app.state.publisher.close()
        metrics.worker_exit()
        await async_redis_client.aclose()
        await async_engine.dispose()
        redis_client.close()
        engine.dispose()


app = FastAPI(title="URL Shortener", lifespan=lifespan)
app.add_middleware(metrics.RequestMetrics)
app.add_api_route("/metrics", metrics.scrape, methods=["GET"], include_in_schema=False)
metrics.monitor_sql(engine)
metrics.monitor_sql(async_engine.sync_engine)


class CreateLinkRequest(BaseModel):
    original_url: AnyHttpUrl


def generate_short_code(length: int = 7) -> str:
    characters = string.ascii_letters + string.digits
    return "".join(
        secrets.choice(characters)
        for _ in range(length)
    )


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post(
    "/api/v1/links",
    status_code=201,
    dependencies=[Depends(enforce_create_limit)],
)
def create_link(data: CreateLinkRequest, request: Request, db: Session = Depends(get_db)):
    original_url = str(data.original_url)
    for _ in range(5):
        short_code = generate_short_code()
        statement = (
            insert(Link)
            .values(short_code=short_code, original_url=original_url)
            .on_conflict_do_nothing(index_elements=[Link.short_code])
            .returning(Link.id)
        )
        if db.scalar(statement) is not None:
            db.commit()
            break
    else:
        raise HTTPException(
            status_code=503,
            detail="Unable to generate short code"
        )

    return {
        "short_code": short_code,
        "short_url": str(
            request.url_for(
                "redirect_link",
                short_code=short_code
            )
        ),
        "original_url": original_url
    }


async def fetch_original_url(short_code: str, db: AsyncSession) -> str:
    result = await db.execute(
        select(Link.original_url).where(Link.short_code == short_code)
    )
    original_url = result.scalar_one_or_none()
    if original_url is None:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return original_url


async def resolve_url(
    short_code: str, db: AsyncSession = Depends(get_async_db)
) -> str:
    original_url = await get_cached_url(short_code)
    metrics.cache.labels("miss" if original_url is None else "hit").inc()
    if original_url is None:
        lock = get_cache_lock(short_code)
        try:
            acquired = await lock.acquire()
        except RedisError:
            acquired = False

        try:
            # Another worker may have filled the cache while we waited.
            original_url = await get_cached_url(short_code)
            if original_url is None:
                original_url = await fetch_original_url(short_code, db)
                if acquired:
                    await cache_url(short_code, original_url)
        finally:
            if acquired:
                try:
                    await lock.release()
                except RedisError:
                    pass

    return original_url


@app.get("/{short_code}", name="redirect_link")
async def redirect_link(
    short_code: str, request: Request, original_url: str = Depends(resolve_url)
):
    request.app.state.publisher.enqueue(short_code, request)
    return RedirectResponse(
        url=original_url,
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/v1/links/{short_code}/analytics")
async def link_analytics(
    short_code: str,
    start_date: date | None = None,
    end_date: date | None = None,
    db: AsyncSession = Depends(get_async_db),
):
    if os.getenv("ENABLE_DEV_ANALYTICS") != "1":
        raise HTTPException(status_code=404, detail="Not found")
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")

    link_id = await db.scalar(select(Link.id).where(Link.short_code == short_code))
    if link_id is None:
        raise HTTPException(status_code=404, detail="Short URL not found")

    filters = [ClickEvent.short_code == short_code]
    if start_date:
        filters.append(ClickEvent.clicked_at >= datetime.combine(start_date, time.min, UTC))
    if end_date:
        filters.append(ClickEvent.clicked_at <= datetime.combine(end_date, time.max, UTC))

    day = cast(func.timezone("UTC", ClickEvent.clicked_at), Date).label("date")
    clicks = func.count().label("clicks")
    daily = await db.execute(
        select(day, clicks).where(*filters).group_by(day).order_by(day)
    )
    daily_clicks = daily.mappings().all()

    source = func.coalesce(func.nullif(ClickEvent.referrer_domain, ""), "unknown").label(
        "referrer_domain"
    )
    top = await db.execute(
        select(source, clicks).where(*filters).group_by(source)
        .order_by(clicks.desc(), source).limit(10)
    )
    return {
        "short_code": short_code,
        "total_clicks": sum(row["clicks"] for row in daily_clicks),
        "daily_clicks": daily_clicks,
        "top_referrers": top.mappings().all(),
    }
