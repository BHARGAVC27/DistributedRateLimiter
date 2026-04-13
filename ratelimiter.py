from collections import defaultdict
import time
import asyncio
import logging

BUCKET_CAPACITY = 25
REFILL_RATE     = 10
REFILL_INTERVAL = 1   # seconds

_buckets: dict[str, dict] = {}
_locks: dict[str, asyncio.Lock] = {}

logger = logging.getLogger("rate_limiter")

async def cleanup_buckets():    
    while True:
        now = time.time()
        to_delete = []
        for user_id, bucket in _buckets.items():
            if now - bucket["last_refill"] > 3600:  # 1 hour
                to_delete.append(user_id)
        for user_id in to_delete:
            del _buckets[user_id]
            if user_id in _locks:
                del _locks[user_id]
        await asyncio.sleep(600)  # Cleanup every 10 minutes

def _get_lock(user_id: str) -> asyncio.Lock:
    if user_id not in _locks:
        _locks[user_id] = asyncio.Lock()
    return _locks[user_id]

class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


def _get_bucket(user_id: str) -> dict:
    if user_id not in _buckets:
        _buckets[user_id] = {
            "tokens":      BUCKET_CAPACITY,
            "last_refill": time.time()
        }
    return _buckets[user_id]


async def is_allowed(user_id: str) -> dict:
    async with _get_lock(user_id):
        bucket   = _get_bucket(user_id)
        now      = time.time()
        elapsed  = now - bucket["last_refill"]

        if elapsed >= REFILL_INTERVAL:
            intervals         = int(elapsed // REFILL_INTERVAL)      # Bug 2+3 fix
            refill_amount     = intervals * REFILL_RATE
            bucket["tokens"]  = min(bucket["tokens"] + refill_amount, BUCKET_CAPACITY)
            bucket["last_refill"] += intervals * REFILL_INTERVAL     # Bug 1 fix ✅

        if bucket["tokens"] <= 0:
            # How long until next refill?
            time_since_last = now - bucket["last_refill"]
            retry_after     = max(1, int(REFILL_INTERVAL - time_since_last))
            logger.warning(f"User {user_id} exceeded rate limit. Retry after {retry_after} seconds.")
            raise RateLimitExceeded(retry_after=retry_after)

        bucket["tokens"] -= 1
        return {
            "limit":     BUCKET_CAPACITY,
            "remaining": int(bucket["tokens"]),
            "window":    REFILL_INTERVAL,
        }