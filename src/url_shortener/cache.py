from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from url_shortener.config import REDIS_URL


CACHE_TTL_SECONDS = 300

redis_options = dict(
    decode_responses=True,
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
)

redis_client = Redis.from_url(REDIS_URL, retry=Retry(NoBackoff(), 0), **redis_options)
async_redis_client = AsyncRedis.from_url(
    REDIS_URL, retry=AsyncRetry(NoBackoff(), 0), **redis_options
)


def get_cache_lock(short_code: str):
    return async_redis_client.lock(
        f"url-shortener:lock:{short_code}", timeout=5, blocking_timeout=1
    )


async def get_cached_url(short_code: str) -> str | None:
    try:
        return await async_redis_client.get(f"url-shortener:link:{short_code}")
    except RedisError:
        return None


async def cache_url(short_code: str, original_url: str) -> None:
    try:
        await async_redis_client.set(
            f"url-shortener:link:{short_code}",
            original_url,
            ex=CACHE_TTL_SECONDS,
        )
    except RedisError:
        # The redirect can still use the URL read from PostgreSQL.
        pass
