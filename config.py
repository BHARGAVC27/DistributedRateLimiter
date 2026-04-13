# config.py  — single source of truth
import os

BUCKET_CAPACITY  = int(os.getenv("RL_BUCKET_CAPACITY", 10))
REFILL_RATE      = int(os.getenv("RL_REFILL_RATE", 5))
REFILL_INTERVAL  = float(os.getenv("RL_REFILL_INTERVAL", 12.0))
SKIP_PATHS       = set(os.getenv("RL_SKIP_PATHS", "/health").split(","))
REDIS_URL        = os.getenv("REDIS_URL", "redis://localhost:6379")
BUCKET_TTL       = int(os.getenv("RL_BUCKET_TTL", 3600))
REDIS_MAX_CONNECTIONS = int(os.getenv("RL_REDIS_MAX_CONNECTIONS", 20))