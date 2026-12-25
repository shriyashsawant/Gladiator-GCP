from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.settings import get_settings
from app.errors.handlers import register_handlers
from app.modules.auth.router import router as auth_router
from app.modules.cases.router import router as cases_router
from app.modules.intake.router import router as intake_router
from app.modules.retrieval.router import router as retrieval_router
from app.modules.workflow.router import router as workflow_router


def health() -> dict[str, str]:
    return {"status": "ok"}


def create_app() -> FastAPI:
    app = FastAPI(title="Email Dispute Management")
    register_handlers(app)
    for router in (auth_router, intake_router, cases_router, workflow_router, retrieval_router):
        app.include_router(router)
    app.add_api_route("/api/health", health)
    static = Path(get_settings().static_dir)
    if static.is_dir():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


app = create_app()
