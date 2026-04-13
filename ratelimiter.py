# rate_limiter.py
import time
import logging
import redis.asyncio as aioredis
from config import (
    BUCKET_CAPACITY,
    REFILL_RATE,
    REFILL_INTERVAL,
    BUCKET_TTL,
    REDIS_URL,
    REDIS_MAX_CONNECTIONS,
)

logger = logging.getLogger("rate_limiter")

# ── Redis client (set during startup) ───────────────────────────
_redis: aioredis.Redis | None = None
_script = None    # compiled Lua script handle


# ── Exception (same interface as before) ────────────────────────
class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


# ── Lua Script ───────────────────────────────────────────────────
# This entire block runs ATOMICALLY inside Redis.
# No other command can run between these lines — that's the guarantee.
# This solves the race condition that asyncio.Lock only fixed locally.
LUA_SCRIPT = """
local key          = KEYS[1]
local capacity     = tonumber(ARGV[1])
local refill_rate  = tonumber(ARGV[2])
local refill_interval = tonumber(ARGV[3])
local now          = tonumber(ARGV[4])
local ttl          = tonumber(ARGV[5])

-- Read current bucket state from Redis hash
local data        = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens      = tonumber(data[1])
local last_refill = tonumber(data[2])

-- First request ever from this user → full bucket
if tokens == nil then
    tokens      = capacity
    last_refill = now
end

-- Refill in fixed windows: +refill_rate tokens every refill_interval seconds
local elapsed = now - last_refill
if elapsed >= refill_interval then
    local intervals = math.floor(elapsed / refill_interval)
    local earned    = intervals * refill_rate
    tokens          = math.min(capacity, tokens + earned)
    last_refill     = last_refill + (intervals * refill_interval)
end

-- Not enough tokens → blocked
if tokens < 1 then
    redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', key, ttl)
    -- How long until next refill window?
    local wait = math.ceil(refill_interval - (now - last_refill))
    if wait < 1 then
        wait = 1
    end
    return {0, wait, 0}
end

-- Consume one token → allowed
tokens = tokens - 1
redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
redis.call('EXPIRE', key, ttl)

return {1, 0, math.floor(tokens)}
"""
#  Returns: {allowed, retry_after_seconds, remaining_tokens}
#           allowed = 1 (pass) or 0 (blocked)


# ── Lifecycle: called from server.py lifespan ────────────────────
async def init_redis():
    """
    Create the connection pool and pre-load the Lua script.
    Called ONCE at startup — not per request.

    Connection Pool:
    Instead of opening a new TCP connection to Redis on every request
    (slow), a pool keeps N connections open and reuses them.
    redis.asyncio creates a pool automatically via from_url().
    """
    global _redis, _script
    _redis = aioredis.from_url(
        REDIS_URL,
        encoding="utf-8",
        decode_responses=False,   # raw bytes — Lua returns integers
        max_connections=REDIS_MAX_CONNECTIONS
    )
    # register_script() sends the Lua code to Redis once and gets back
    # a callable. Calling it later uses EVALSHA (hash lookup) — faster
    # than sending the full script text every time.
    _script = _redis.register_script(LUA_SCRIPT)
    await _redis.ping()           # fail fast if Redis is unreachable
    logger.info("Redis connected: %s", REDIS_URL)


async def close_redis():
    """Called on server shutdown — closes all pool connections cleanly."""
    if _redis:
        await _redis.aclose()
        logger.info("Redis connection closed.")


# ── Main entry point (same interface as single-node version) ─────
async def is_allowed(user_id: str) -> dict:
    """
    Ask Redis: can this user make a request?

    Returns metadata dict if ALLOWED.
    Raises RateLimitExceeded if BLOCKED.

    middleware.py calls this exactly the same way as before —
    the only change there is adding 'await'.
    """
    if _redis is None:
        raise RuntimeError("Redis not initialised. Call init_redis() at startup.")

    now = time.time()

    # Execute the Lua script atomically in Redis.
    # keys  → list of Redis key names the script touches (Redis cluster routing uses this)
    # args  → parameters passed into the script as ARGV[1], ARGV[2], ...
    result = await _script(
        keys=[f"rl:{user_id}"],
        args=[BUCKET_CAPACITY, REFILL_RATE, REFILL_INTERVAL, now, BUCKET_TTL]
    )

    # result is a list of 3 integers returned by the Lua script
    allowed, retry_after, remaining = int(result[0]), int(result[1]), int(result[2])

    if not allowed:
        logger.warning("RATE_LIMITED user=%s retry_after=%ss", user_id, retry_after)
        raise RateLimitExceeded(retry_after=retry_after)

    logger.debug("ALLOWED user=%s remaining=%s", user_id, remaining)
    return {
        "limit":     BUCKET_CAPACITY,
        "remaining": remaining,
        "window":    REFILL_INTERVAL,
    }