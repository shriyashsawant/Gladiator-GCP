"""The SOP service: the same image as the API, run as a second Cloud Run service.

Start it with `uvicorn app.sop_service:app`. It only receives "a SOP file changed" events.
"""

from fastapi import FastAPI

from app.errors.handlers import register_handlers
from app.modules.retrieval.events import router

app = FastAPI(title="SOP indexing")
register_handlers(app)
app.include_router(router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
