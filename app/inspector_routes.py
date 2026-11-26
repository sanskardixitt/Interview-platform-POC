"""POC inspector API: the request traces recorded by ``app.observability``.

Disabled (404) unless INSPECTOR_ENABLED=true. Traces contain evaluation prompts
and signals, so in production this would sit behind recruiter auth, or be off.
"""

from fastapi import APIRouter, HTTPException

from app import config, observability

router = APIRouter(prefix="/api/v2", tags=["POC inspector"])


def _require_enabled() -> None:
    if not config.INSPECTOR_ENABLED:
        raise HTTPException(status_code=404, detail="Inspector is disabled (set INSPECTOR_ENABLED=true).")


@router.get("/inspector")
def inspector_status() -> dict:
    return {"enabled": config.INSPECTOR_ENABLED, "capacity": observability.MAX_TRACES}


@router.get("/traces")
def list_traces(session_id: str | None = None, limit: int = 50) -> list[dict]:
    _require_enabled()
    return [t.summary() for t in observability.STORE.recent(session_id, max(1, min(limit, 200)))]


@router.get("/traces/{request_id}")
def get_trace(request_id: str) -> dict:
    _require_enabled()
    trace = observability.STORE.get(request_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found (it may have been evicted or the app restarted).")
    return trace.as_dict()
