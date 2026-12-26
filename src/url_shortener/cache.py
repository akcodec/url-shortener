from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from url_shortener.config import REDIS_URL


CACHE_TTL_SECONDS = 300

redis_client = Redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
    retry=Retry(NoBackoff(), 0),
)


def get_cached_url(short_code: str) -> str | None:
    try:
        return redis_client.get(f"url-shortener:link:{short_code}")
    except RedisError:
        return None


def cache_url(short_code: str, original_url: str) -> None:
    try:
        redis_client.set(
            f"url-shortener:link:{short_code}",
            original_url,
            ex=CACHE_TTL_SECONDS,
        )
    except RedisError:
        # The redirect can still use the URL read from PostgreSQL.
        pass
