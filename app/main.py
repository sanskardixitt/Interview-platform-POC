import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api_routes import router
from app.database import init_local_database
from app.evaluation_routes import router as evaluation_router
from app.health import check_database, collect_health

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    try:
        init_local_database()
    except Exception:
        logger.exception("Could not prepare the local database")
    try:
        database_status, database_detail = check_database()
        if database_status == "schema_mismatch":
            logger.error("%s", database_detail)
    except Exception:
        logger.exception("Could not check the database schema")
    yield


app = FastAPI(
    title="R04 Question Generation POC",
    description="Generate structured interview questions locally with Ollama.",
    version="0.1.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
app.include_router(router)
app.include_router(evaluation_router)


@app.get("/api/health")
def health() -> dict:
    return collect_health()


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")