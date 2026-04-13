# middleware.py — only change: add 'await' to is_allowed
from fastapi import Request
from fastapi.responses import JSONResponse
from ratelimiter import is_allowed, RateLimitExceeded
from config import BUCKET_CAPACITY, REFILL_INTERVAL, SKIP_PATHS


async def rate_limit_middleware(request: Request, call_next):
    public_paths = {
        "/",
        "/dashboard",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/favicon.ico",
    }

    if request.url.path in SKIP_PATHS or request.url.path in public_paths:
        return await call_next(request)

    user_id = request.headers.get("X-User-ID")
    if not user_id:
        return JSONResponse(status_code=400, content={"error": "Missing X-User-ID header"})

    try:
        meta = await is_allowed(user_id)   # ← only change: added 'await'

    except RateLimitExceeded as e:
        return JSONResponse(
            status_code=429,
            content={
                "error":   "Rate limit exceeded",
                "message": f"Too many requests. Retry in {e.retry_after}s.",
                "user_id": user_id,
            },
            headers={
                "Retry-After":           str(e.retry_after),
                "X-RateLimit-Limit":     str(BUCKET_CAPACITY),
                "X-RateLimit-Remaining": "0",
            }
        )

    response = await call_next(request)
    response.headers["X-RateLimit-Limit"]     = str(meta["limit"])
    response.headers["X-RateLimit-Remaining"] = str(meta["remaining"])
    response.headers["X-RateLimit-Window"]    = f"{meta['window']}s"
    return response