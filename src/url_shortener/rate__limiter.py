"""Rate limiting algorithms and their behavior.

Algorithm       Behavior
Fixed Window    Limits requests within a fixed duration.
Sliding Window  Tracks requests within a recent duration.
Token Bucket    Allows controlled bursts.
Leaky Bucket    Processes traffic at a relatively uniform rate.
"""

from fastapi import Request, HTTPException
from redis.exceptions import RedisError

from url_shortener.cache import redis_client


LIMIT = 10
WINDOW = 60


RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])

if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

return {count, redis.call('TTL', KEYS[1])}
"""


def enforce_create_limit(request: Request):

    client_ip = request.client.host
    key = f"rate_limit:create:{client_ip}"

    try:
        count, ttl = redis_client.eval(
            RATE_LIMIT_SCRIPT,
            1,
            key,
            WINDOW
        )

    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Rate limiter unavailable"
        )

    if count > LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many requests",
            headers={
                "Retry-After": str(max(ttl, 1))
            }
        )