from fastapi import Request
from fastapi.responses import JSONResponse
from ratelimiter import is_allowed, RateLimitExceeded, REFILL_INTERVAL, BUCKET_CAPACITY
from config import SKIP_PATHS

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
        return JSONResponse(
            status_code=400,
            content = {
                "error": "Missing User-ID"
            }
        )
    
    try:
        meta = await is_allowed(user_id)
    except RateLimitExceeded as e:
        return JSONResponse(
            status_code=429,
            content = {
                "error": "Rate limit exceeded",
                "message": f"Please try again in {e.retry_after} seconds",
                "user_id": user_id
            },
            headers = {
                "Retry-After": str(e.retry_after),
                "X-RateLimit-Limit": str(BUCKET_CAPACITY),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(REFILL_INTERVAL)
            }
        )
    
    response = await call_next(request)
    response.headers["X-RateLimit-Limit"] = str(meta["limit"])
    response.headers["X-RateLimit-Remaining"] = str(meta["remaining"])
    response.headers["X-RateLimit-Reset"] = str(meta["window"])
    return response
