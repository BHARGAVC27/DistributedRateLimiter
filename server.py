# server.py
import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from middleware import rate_limit_middleware
from ratelimiter import init_redis, close_redis

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──────────────────────────────
    # Runs once before the server starts accepting requests.
    # Connects to Redis and pre-loads the Lua script.
    await init_redis()
    yield
    # ── Shutdown ─────────────────────────────
    # Runs when the server is stopping (Ctrl+C, SIGTERM).
    # Closes Redis connection pool gracefully.
    await close_redis()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-RateLimit-Limit", "X-RateLimit-Remaining",
                    "X-RateLimit-Window", "Retry-After"],
)

app.middleware("http")(rate_limit_middleware)


@app.get("/")
def read_root(): return {"message": "You are on server"}

@app.get("/dashboard")
def dashboard():
    return FileResponse("dashboard.html")

@app.get("/health")
def health(): return {"status": "ok"}

@app.get("/data")
def get_data(): return {"message": "Here is some data!"}