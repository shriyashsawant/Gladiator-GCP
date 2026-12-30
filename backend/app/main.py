"""Starts the application: connects the routers, loads the records and serves the web page."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.request_log import record
from app.core.safety import protect
from app.core.settings import get_settings
from app.errors.handlers import register_handlers
from app.modules.auth.router import router as auth_router
from app.modules.cases.router import admin_router as admin_cases_router
from app.modules.cases.router import router as cases_router
from app.modules.intake.router import router as intake_router
from app.modules.records import repository as records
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
    # The API description pages list every address, so they are only shown on a laptop.
    local = get_settings().app_env == "local"
    app = FastAPI(
        title="Email Dispute Management",
        lifespan=lifespan,
        docs_url="/docs" if local else None,
        redoc_url=None,
        openapi_url="/openapi.json" if local else None,
    )
    app.middleware("http")(protect)
    app.middleware("http")(record)  # added last, so refused requests are logged too
    register_handlers(app)
    for router in (auth_router, intake_router, cases_router, workflow_router, retrieval_router):
        app.include_router(router)
    app.include_router(admin_cases_router)
    app.add_api_route("/api/health", health)
    static = Path(get_settings().static_dir)
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


app = create_app()
