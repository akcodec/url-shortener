import secrets
import string
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import AnyHttpUrl, BaseModel
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from url_shortener.cache import async_redis_client, cache_url, get_cache_lock, get_cached_url, redis_client
from url_shortener.database import async_engine, engine, get_async_db, get_db
from url_shortener.kafka_producer import ClickPublisher
from url_shortener.models import Link
from url_shortener.rate__limiter import enforce_create_limit


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.publisher = ClickPublisher()
    try:
        yield
    finally:
        await app.state.publisher.close()
        await async_redis_client.aclose()
        await async_engine.dispose()
        redis_client.close()
        engine.dispose()


app = FastAPI(title="URL Shortener", lifespan=lifespan)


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
