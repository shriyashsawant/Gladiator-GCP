from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.settings import get_settings
from app.errors.handlers import register_handlers
from app.modules.auth.router import router as auth_router
from app.modules.cases.router import router as cases_router
from app.modules.intake.router import router as intake_router
from app.modules.records import repository as records
from app.modules.retrieval.events import router as events_router
from app.modules.retrieval.router import router as retrieval_router
from app.modules.workflow.router import router as workflow_router


def health() -> dict[str, str]:
    return {"status": "ok"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    records.build(settings.sqlite_path, settings.records_path)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Email Dispute Management", lifespan=lifespan)
    register_handlers(app)
    routers = (auth_router, intake_router, cases_router, workflow_router, retrieval_router)
    for router in (*routers, events_router):
        app.include_router(router)
    app.add_api_route("/api/health", health)
    static = Path(get_settings().static_dir)
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


app = create_app()
