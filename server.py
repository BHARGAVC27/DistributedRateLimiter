import asyncio
import logging
from fastapi import FastAPI
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
from ratelimiter import cleanup_buckets
from middleware import rate_limit_middleware


app = FastAPI()
app.middleware("http")(rate_limit_middleware)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s"
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(cleanup_buckets())
    yield
    task.cancel()

app.router.lifespan_context = lifespan

@app.get("/")  
def read_root(): return {"message": "You are on server"}

@app.get("/dashboard")
def dashboard():
    return FileResponse("dashboard.html")

@app.get("/health")
def health(): return {"status": "ok"}

@app.get("/data")
def get_data(): return {"message": "Here is some data!"}