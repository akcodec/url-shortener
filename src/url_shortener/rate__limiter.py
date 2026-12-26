from fastapi import Request, HTTPException
from redis.exceptions import RedisError

from url_shortener.cache import redis_client


CAPACITY = 12
REFILL_SECONDS = 5


TOKEN_BUCKET_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_seconds = tonumber(ARGV[2])

local time = redis.call('TIME')
local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

local data = redis.call(
    'HMGET', key, 'tokens', 'last_updated'
)

local tokens = tonumber(data[1]) or capacity
local last_updated = tonumber(data[2]) or now

local elapsed = math.max(0, now - last_updated)

tokens = math.min(
    capacity,
    tokens + elapsed / refill_seconds
)

local allowed = 0
local retry_after = 0

if tokens >= 1 then
    tokens = tokens - 1
    allowed = 1
else
    retry_after = math.ceil(
        (1 - tokens) * refill_seconds
    )
end

redis.call(
    'HSET', key,
    'tokens', tokens,
    'last_updated', now
)

redis.call(
    'EXPIRE', key,
    math.ceil(capacity * refill_seconds) + 1
)

return {allowed, math.floor(tokens), retry_after}
"""


def enforce_create_limit(request: Request):

    client_ip = request.client.host
    key = f"token_bucket:create:{client_ip}"

    try:
        allowed, remaining, retry_after = redis_client.eval(
            TOKEN_BUCKET_SCRIPT,
            1,
            key,
            CAPACITY,
            REFILL_SECONDS
        )

    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Rate limiter unavailable"
        )

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)}
        )