import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api_routes import router
from app.database import init_local_database
from app.evaluation_routes import router as evaluation_router
from app.followup.routes import router as followup_router
from app.health import check_database, collect_health
from app.inspector_routes import router as inspector_router
from app.question_sets.routes import router as question_set_router
from app.observability import RequestTracingMiddleware
from app.voice.providers import close_http_client
from app.voice.routes import router as voice_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
WEB_DIST = PROJECT_ROOT / "web" / "dist"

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
    await close_http_client()


app = FastAPI(
    title="R04 Question Generation POC",
    description="Generate interview questions and run signal-driven follow-up interviews.",
    version="0.1.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
app.include_router(router)
app.include_router(evaluation_router)
app.include_router(followup_router)
app.include_router(voice_router)
app.include_router(question_set_router)
app.include_router(inspector_router)
# Outermost: every request gets an X-Request-ID, Server-Timing and an access-log line.
app.add_middleware(RequestTracingMiddleware)


@app.get("/api/health")
def health() -> dict:
    return collect_health()


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/interview", include_in_schema=False)
def interview_page() -> RedirectResponse:
    return RedirectResponse("/app/", status_code=308)


# Single-page app for the follow-up interview (candidate exam + recruiter console).
@app.get("/app", include_in_schema=False)
@app.get("/app/{path:path}", include_in_schema=False)
def web_app(path: str = ""):
    index = WEB_DIST / "index.html"
    if not index.exists():
        return HTMLResponse(
            "<p>The web UI has not been built. Run <code>docker compose up -d --build app</code>.</p>",
            status_code=503,
        )
    if path:
        root = WEB_DIST.resolve()
        candidate = (WEB_DIST / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            hashed = path.startswith("assets/")
            headers = {"Cache-Control": "public, max-age=31536000, immutable"} if hashed else {}
            return FileResponse(candidate, headers=headers)
        if path.startswith("assets/"):
            raise HTTPException(status_code=404)
    # Client-side routes (/app/exam/..., /app/review/...) all get index.html.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
